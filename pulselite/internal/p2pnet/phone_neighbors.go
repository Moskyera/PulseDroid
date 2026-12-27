// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"net/netip"
	"time"

	"github.com/ethereum/go-ethereum/p2p/enode"
)

type neighborSource interface {
	PulseNeighbors(*enode.Node) ([]*enode.Node, error)
	RequestENR(*enode.Node) (*enode.Node, error)
}

// Keep the built-in bootnodes independent of the local cache. Reuse up to
// sixteen public discovery endpoints learned on this device. These can
// bootstrap discv4 even when their TCP peer slots are full. No cached
// address is treated as an active proof provider after a restart.
func (n *Node) warmBootstrap(boot []*enode.Node) []*enode.Node {
	out := append([]*enode.Node(nil), boot...)
	seen := make(map[enode.ID]bool)
	for _, nd := range boot {
		seen[nd.ID()] = true
	}
	for _, nd := range append(n.good.nodes(), n.hints.nodes()...) {
		if len(out)-len(boot) >= maxGoodPeers {
			break
		}
		if !discoveryAddress(nd) || nd.TCP() == 0 || seen[nd.ID()] || nd.ValidateComplete() != nil {
			continue
		}
		seen[nd.ID()] = true
		out = append(out, nd)
	}
	return out
}

// Keep discovery traffic bounded even when the network is unavailable.
// Only this worker accesses the cooldown tables.
type neighborRound struct {
	asked map[enode.ID]time.Time
	seen  map[enode.ID]time.Time
}

func discoveryAddress(nd *enode.Node) bool {
	if nd == nil || nd.UDP() <= 1024 {
		return false
	}
	a := nd.IPAddr().Unmap()
	return a.IsGlobalUnicast() && !a.IsPrivate() && !netip.MustParsePrefix("100.64.0.0/10").Contains(a)
}

func (n *Node) startNeighbors() {
	d := n.srv.DiscoveryV4()
	if d == nil {
		return
	}
	r := &retryNodes{candidates: make(chan *enode.Node, 6), closed: make(chan struct{})}
	n.dialMix.AddSource(r)
	n.workers.Add(1)
	go func() {
		defer n.workers.Done()
		defer r.Close()
		t := time.NewTicker(12 * time.Second)
		defer t.Stop()
		var round neighborRound
		var nextStandbySearch time.Time
		for {
			select {
			case <-n.quit:
				return
			case <-r.closed:
				return
			case now := <-t.C:
				if !d.TableInitialized() {
					continue
				}
				active := n.proofPeerCount(now)
				if active >= 2 || (active == 1 && now.Before(nextStandbySearch)) {
					continue
				}
				nextStandbySearch = now.Add(time.Minute)
				round.run(n, d, r.candidates, now)
			}
		}
	}()
}

// The general discovery DHT is shared with other chains. Supplement it with
// one hop from a responding PulseChain node. Prefer the least recently
// queried source. Never feed an unsigned neighbor reply to the TCP dialer.
func (r *neighborRound) run(n *Node, d neighborSource, out chan<- *enode.Node, now time.Time) {
	if r.asked == nil {
		r.asked, r.seen = make(map[enode.ID]time.Time), make(map[enode.ID]time.Time)
	}
	for _, m := range []map[enode.ID]time.Time{r.asked, r.seen} {
		for id, t := range m {
			if now.Sub(t) >= 10*time.Minute {
				delete(m, id)
			}
		}
	}
	var source *enode.Node
	for _, nd := range append(n.neighbors.nodes(), n.hints.nodes()...) {
		if !discoveryAddress(nd) || n.isEvicted(nd.ID()) || now.Sub(r.asked[nd.ID()]) < time.Minute {
			continue
		}
		if source == nil || r.asked[nd.ID()].Before(r.asked[source.ID()]) {
			source = nd
		}
	}
	if source == nil {
		return
	}
	r.asked[source.ID()] = now
	// A partial response can accompany a timeout.
	nodes, _ := d.PulseNeighbors(source)
	requests := 0
	for _, nd := range nodes {
		select {
		case <-n.quit:
			return
		default:
		}
		if requests >= 6 || n.proofPeerCount(time.Now()) >= 2 {
			return
		}
		if !discoveryAddress(nd) || nd.ID() == source.ID() || n.isEvicted(nd.ID()) || !r.seen[nd.ID()].IsZero() {
			continue
		}
		r.seen[nd.ID()] = now
		requests++
		candidate, err := d.RequestENR(nd)
		if err != nil || candidate == nil || candidate.ID() != nd.ID() || candidate.Seq() == 0 ||
			!discoveryAddress(candidate) || !n.discoveredCandidate(candidate) {
			continue
		}
		n.neighbors.add(candidate)
		n.diagnostics.neighbors.Add(1)
		select {
		case out <- candidate:
		case <-n.quit:
			return
		default:
			return
		}
	}
}
