// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"bytes"
	"context"
	"errors"
	"sync"
	"sync/atomic"
	"time"

	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/eth/protocols/eth"
	"github.com/ethereum/go-ethereum/eth/protocols/snap"
	"github.com/ethereum/go-ethereum/ethdb/memorydb"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/ethereum/go-ethereum/p2p/discover/v4wire"
	"github.com/ethereum/go-ethereum/p2p/enode"
	"github.com/ethereum/go-ethereum/p2p/enr"
	"github.com/ethereum/go-ethereum/rlp"
	"github.com/ethereum/go-ethereum/trie"
)

func (n *Node) mobileDiscovery() bool { return n.cfg.DNSDiscovery && n.cfg.NetworkID == 369 }

type phoneCounters struct {
	requests, replies, timeouts, empty, rejected, valid atomic.Uint64
	neighbors, refreshed                                atomic.Uint64
}

// PeerDiagnostics reports process totals, never addresses or account keys.
// In-flight and cancelled hedges are attempts, not peer failures.
func (n *Node) PeerDiagnostics() map[string]uint64 {
	c := &n.diagnostics
	data := map[string]uint64{
		"snapEth69":       0,
		"accountAttempts": c.requests.Load(), "accountReplies": c.replies.Load(),
		"accountTimeouts": c.timeouts.Load(), "emptyReplies": c.empty.Load(),
		"rejectedReplies": c.rejected.Load(), "validProofs": c.valid.Load(),
		"neighborCandidates": c.neighbors.Load(), "refreshedCandidates": c.refreshed.Load(),
	}
	n.mu.RLock()
	defer n.mu.RUnlock()
	for _, p := range n.peers {
		if p.rw(true) != nil && p.rw(false) != nil && p.ethVer.Load() == eth.ETH69 {
			data["snapEth69"]++
		}
	}
	return data
}

func savedID(g *goodPeers, id enode.ID) bool {
	if g == nil {
		return false
	}
	g.mu.Lock()
	defer g.mu.Unlock()
	for _, nd := range g.list {
		if nd.ID() == id {
			return true
		}
	}
	return false
}

// Keep longer cooldowns for unproven peers that repeatedly timed out.
// Only known providers or signed SNAP hints should get the short retry.
func (n *Node) retryDelay(pp *peer, delay time.Duration) time.Duration {
	if !n.mobileDiscovery() {
		return delay
	}
	id := pp.p.ID()
	if n.isPreferred(id) {
		return min(delay, 30*time.Second)
	}
	if delay == silentBan && !n.hasProof(time.Now()) &&
		(pp.proved.Load() > 0 || savedID(n.good, id) || savedID(n.hints, id)) {
		return time.Minute
	}
	return delay
}

// Old PulseChain records can share fork IDs with pre-fork Ethereum. Let
// the signed DNS tree seed discovery over UDP, but reserve TCP attempts
// for the active fork. Records without snap can still offer it at handshake.
func (n *Node) discoveredCandidate(nd *enode.Node) bool {
	if !n.dialable(nd) {
		return false
	}
	return !n.mobileDiscovery() || n.currentCandidate(nd)
}

func (n *Node) currentCandidate(nd *enode.Node) bool {
	var e ethENR
	if nd.Load(&e) != nil || e.ForkID.Hash != n.status().ForkID.Hash ||
		nd.TCP() == 0 || !nd.IP().IsGlobalUnicast() || nd.IP().IsPrivate() {
		return false
	}
	// Both DNS discovery and RequestENR checked the signed record already.
	// Capture rare SNAP announcements even if this particular dial failed.
	var advertised struct {
		Rest []rlp.RawValue `rlp:"tail"`
	}
	if n.hints != nil && nd.Seq() > 0 && nd.Load(enr.WithEntry("snap", &advertised)) == nil {
		n.hints.add(nd)
	}
	return true
}

// snap/1 can start before the eth handshake. Ignore half-open sessions
// and the candidate itself, and count only unproven eth/68 SNAP trials.
func (n *Node) mobileSlots(exclude enode.ID) (history, trials int) {
	n.mu.RLock()
	defer n.mu.RUnlock()
	id := exclude.String()
	for _, pp := range n.peers {
		if pp.id == id || pp.rw(false) == nil {
			continue
		}
		if pp.rw(true) == nil && (pp.p == nil || !hasSnap(pp.p)) {
			history++
		} else if pp.ethVer.Load() != eth.ETH69 && pp.proved.Load() == 0 {
			trials++
		}
	}
	return history, trials
}

func (n *Node) admitHistoryOrTrial(p *p2p.Peer, version uint) bool {
	if servesState(p, version) {
		return true
	}
	if !n.mobileDiscovery() {
		return n.ethOnlyPeers() < maxEthOnly
	}
	if hasSnap(p) && n.isPreferred(p.ID()) {
		return true
	}
	history, trials := n.mobileSlots(p.ID())
	eco := n.cfg.MaxPeers > 0 && n.cfg.MaxPeers <= 16
	if !hasSnap(p) {
		if eco {
			return history < 3
		}
		return history < maxEthOnly
	}
	// Reserve two of Eco's eight outbound slots for state providers.
	limit := 4
	if eco {
		limit = 3
	}
	return trials < limit || savedID(n.good, p.ID()) ||
		(trials == limit && savedID(n.hints, p.ID()) && n.cfg.MaxPeers > 16)
}

// Verify the requested leaf before the hedged request chooses a winner.
// The backend still verifies the full account and storage independently.
func checkAccountProof(root, key common.Hash, r *snap.AccountRangePacket) (err error) {
	// Background standby checks run outside request's normal panic guard.
	defer func() {
		if recover() != nil {
			err = errors.New("malformed account proof")
		}
	}()
	if r == nil || len(r.Proof) == 0 || len(r.Proof) > 256 || len(r.Accounts) > 1 {
		return errors.New("invalid single-account range proof")
	}
	db := memorydb.New()
	for _, enc := range r.Proof {
		if err := db.Put(crypto.Keccak256(enc), enc); err != nil {
			return err
		}
	}
	value, err := trie.VerifyProof(root, key[:], db)
	if err != nil {
		return err
	}
	var leaf []byte
	if len(r.Accounts) > 0 {
		a := r.Accounts[0]
		if a == nil || a.Hash.Cmp(key) < 0 {
			return errors.New("invalid account range origin")
		}
		// If the key is absent snap may return its successor.
		if a.Hash == key {
			leaf, err = types.FullAccountRLP(a.Body)
			if err != nil {
				return err
			}
		}
	}
	if !bytes.Equal(value, leaf) {
		return errors.New("account does not match proof")
	}
	return nil
}

func (n *Node) hasProof(now time.Time) bool {
	return n.proofPeerCount(now) > 0
}

// ProofPeers counts current connections that recently delivered an
// independently verified account proof, including proven absence.
func (n *Node) ProofPeers() int { return n.proofPeerCount(time.Now()) }

func (n *Node) proofPeerCount(now time.Time) int {
	n.mu.RLock()
	defer n.mu.RUnlock()
	count := 0
	for _, p := range n.peers {
		if last := p.proved.Load(); last > 0 && now.Sub(time.Unix(0, last)) < evictIdle &&
			p.rw(true) != nil && p.rw(false) != nil {
			count++
		}
	}
	return count
}

// Submit remembered addresses as ordinary dial candidates. Static peers
// have priority over discovery and can occupy every mobile outbound slot.
type retryNodes struct {
	candidates chan *enode.Node
	closed     chan struct{}
	once       sync.Once
	cur        *enode.Node
}

func (r *retryNodes) Close()            { r.once.Do(func() { close(r.closed) }) }
func (r *retryNodes) Node() *enode.Node { return r.cur }
func (r *retryNodes) Next() bool {
	select {
	case <-r.closed:
		return false
	case r.cur = <-r.candidates:
		return true
	}
}

func (n *Node) nextSaved(cursor *int) *enode.Node {
	nodes := n.good.nodes()
	if n.hints != nil {
		nodes = append(nodes, n.hints.nodes()...)
	}
	for range nodes {
		nd := nodes[*cursor%len(nodes)]
		*cursor = (*cursor + 1) % len(nodes)
		n.mu.RLock()
		_, connected := n.peers[nd.ID().String()]
		n.mu.RUnlock()
		if !connected && nd.IP().IsGlobalUnicast() && !nd.IP().IsPrivate() && nd.TCP() > 0 && !n.isEvicted(nd.ID()) {
			return nd
		}
	}
	return nil
}

type seedDiscovery interface {
	Ping(*enode.Node) (*v4wire.Pong, error)
	RequestENR(*enode.Node) (*enode.Node, error)
}

// DNS entries may predate a fork. A newer sequence in a pong prompts
// a signed ENR request, never a TCP dial based on the pong itself.
func (n *Node) refreshSeed(d seedDiscovery, seed *enode.Node) *enode.Node {
	if !discoveryAddress(seed) || n.isEvicted(seed.ID()) {
		return nil
	}
	pong, err := d.Ping(seed)
	if err != nil || pong == nil || pong.ENRSeq <= seed.Seq() {
		return nil
	}
	updated, err := d.RequestENR(seed)
	if err != nil || updated == nil || updated.ID() != seed.ID() || updated.Seq() <= seed.Seq() ||
		!discoveryAddress(updated) || !n.discoveredCandidate(updated) {
		return nil
	}
	n.neighbors.add(updated)
	n.diagnostics.refreshed.Add(1)
	return updated
}

// One worker handles redial and discv4 recovery. DNS candidates immediately
// reach the TCP dialer even when Android blocks UDP. The signed tree iterator
// already rechecks its root; never accumulate replacement iterators.
func (n *Node) startRecovery(seeds <-chan *enode.Node) {
	r := &retryNodes{candidates: make(chan *enode.Node, 1), closed: make(chan struct{})}
	n.dialMix.AddSource(r)
	n.workers.Add(1)
	go func() {
		defer n.workers.Done()
		defer r.Close()
		// During a cold start or reconnection, keep up with the tree's
		// two queries/second. Once warm, only revisit saved addresses.
		t := time.NewTicker(500 * time.Millisecond)
		defer t.Stop()
		cursor, boot := 0, 0
		retry := func() {
			if nd := n.nextSaved(&cursor); nd != nil {
				select {
				case r.candidates <- nd:
				default:
				}
			}
		}
		retry()
		var since, nextRetry, nextPing, nextBoot, nextTable, nextStandby time.Time
		for {
			select {
			case <-n.quit:
				return
			case <-r.closed:
				return
			case now := <-t.C:
				if !now.Before(nextRetry) {
					retry()
					nextRetry = now.Add(6 * time.Second)
				}
				if n.hasProof(now) {
					if !now.Before(nextStandby) {
						nextStandby = now.Add(30 * time.Second)
						n.checkStandby(now)
					}
					since = time.Time{}
					select {
					case <-seeds:
					default:
					} // discard stale seeds while healthy
					continue
				}
				// Early inbound contacts are discarded by discv4 during its
				// initial refresh. Wait before inviting the reciprocal ping.
				// Direct TCP dials and saved-peer retries stay active.
				if n.srv == nil {
					continue
				}
				d := n.srv.DiscoveryV4()
				if d == nil || !d.TableInitialized() {
					continue
				}
				if !now.Before(nextTable) {
					nextTable = now.Add(30 * time.Second)
					for _, bucket := range d.TableBuckets() {
						for _, record := range bucket {
							if record.Live && record.Node.Seq() > 0 {
								n.discoveredCandidate(record.Node)
							}
						}
					}
				}
				if since.IsZero() {
					since = now
				}
				if now.Before(nextPing) {
					continue
				}
				var seed *enode.Node
				select {
				case seed = <-seeds:
				default:
					if now.Before(nextBoot) {
						continue
					}
					nextBoot = now.Add(12 * time.Second)
					if nodes := n.srv.BootstrapNodes; len(nodes) > 0 {
						seed = nodes[boot%len(nodes)]
						boot++
					}
				}
				if seed != nil && !n.isEvicted(seed.ID()) && seed.UDP() > 0 {
					if now.Sub(since) >= 90*time.Second {
						nextPing = now.Add(5 * time.Second)
					}
					if updated := n.refreshSeed(d, seed); updated != nil {
						select {
						case r.candidates <- updated:
						default:
						}
					}
				}
			}
		}
	}()
}

// Fast peers win most hedged reads. Test a second source independently,
// using only the public readiness account. Never duplicate a wallet query.
// The worker runs off the RPC path and never fills the application cache.
func (n *Node) checkStandby(now time.Time) {
	if n.cfg.ProbeAccount == (common.Address{}) || n.cfg.Head == nil || n.proofPeerCount(now) != 1 {
		return
	}
	h := n.cfg.Head()
	if h == nil {
		return
	}
	var selected *peer
	for _, p := range n.candidates(true) {
		if p.p == nil || p.inflite.Load() > 0 || p.benched.Load() > now.UnixNano() {
			continue
		}
		if last := p.proved.Load(); last > 0 && now.Sub(time.Unix(0, last)) < evictIdle {
			continue
		}
		if p.ethVer.Load() != eth.ETH69 && !savedID(n.hints, p.p.ID()) && !savedID(n.good, p.p.ID()) {
			continue
		}
		if selected == nil || p.probed.Load() < selected.probed.Load() {
			selected = p
		}
	}
	if selected == nil {
		return
	}
	selected.probed.Store(now.UnixNano())
	key := crypto.Keccak256Hash(n.cfg.ProbeAccount.Bytes())
	_, _ = n.attempt(context.Background(), "account", selected, true, snap.AccountRangeMsg, 2300*time.Millisecond,
		func(rw p2p.MsgReadWriter, id uint64) error {
			return p2p.Send(rw, snap.GetAccountRangeMsg, &snap.GetAccountRangePacket{ID: id, Root: h.Root, Origin: key, Limit: key, Bytes: 1})
		}, func(v any) error {
			r, err := as[*snap.AccountRangePacket](v)
			if err != nil {
				return err
			}
			if r == nil || len(r.Proof) == 0 && len(r.Accounts) == 0 {
				return errEmpty
			}
			return checkAccountProof(h.Root, key, r)
		})
}
