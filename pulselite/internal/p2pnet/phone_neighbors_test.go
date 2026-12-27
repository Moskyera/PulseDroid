// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"errors"
	"net"
	"testing"
	"time"

	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/eth/protocols/eth"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/ethereum/go-ethereum/p2p/discover/v4wire"
	"github.com/ethereum/go-ethereum/p2p/enode"
	"github.com/ethereum/go-ethereum/p2p/enr"
)

type phoneNeighborSource struct {
	seq      uint64
	nodes    []*enode.Node
	records  map[enode.ID]*enode.Node
	sources  []enode.ID
	requests []enode.ID
	onLookup func()
}

func (d *phoneNeighborSource) Ping(*enode.Node) (*v4wire.Pong, error) {
	return &v4wire.Pong{ENRSeq: d.seq}, nil
}

func TestPhoneRefreshSeedAndRetry(t *testing.T) {
	n, d, active := phoneNeighborFixture(t)
	old := enode.NewV4(active.Pubkey(), active.IP(), 30303, 30303)
	d.records[old.ID()] = active
	if n.refreshSeed(d, old) != nil || len(d.requests) != 0 {
		t.Fatal("unmodified seed caused a lookup")
	}
	d.seq = active.Seq()
	d.records[old.ID()] = signedNeighbor(t, n, "192.0.2.7", true)
	if n.refreshSeed(d, old) != nil || len(n.hints.nodes()) != 0 {
		t.Fatal("identity mismatch accepted")
	}
	d.records[old.ID()] = active
	if n.refreshSeed(d, old) != active || n.PeerDiagnostics()["refreshedCandidates"] != 1 || n.ProofPeers() != 0 {
		t.Fatal("signed refresh was lost or counted as proof")
	}
	unknown := admissionPeer(t, 12, eth.ETH68, true)
	if n.retryDelay(unknown, silentBan) != silentBan {
		t.Fatal("recycled an unproven silent peer")
	}
	unknown.proved.Store(time.Now().UnixNano())
	if n.retryDelay(unknown, silentBan) != time.Minute {
		t.Fatal("lost proven peer priority")
	}
	hint := &peer{p: p2p.NewPeer(active.ID(), "test", nil)}
	if n.retryDelay(hint, silentBan) != time.Minute || n.retryDelay(hint, evictBan) != evictBan {
		t.Fatal("unexpected SNAP retry delay")
	}
}

func (d *phoneNeighborSource) PulseNeighbors(nd *enode.Node) ([]*enode.Node, error) {
	d.sources = append(d.sources, nd.ID())
	// A discv4 timeout can still return a partial neighbor list.
	return d.nodes, errors.New("partial reply")
}

func (d *phoneNeighborSource) RequestENR(nd *enode.Node) (*enode.Node, error) {
	d.requests = append(d.requests, nd.ID())
	if d.onLookup != nil {
		d.onLookup()
	}
	if record, ok := d.records[nd.ID()]; ok {
		return record, nil
	}
	return nil, errors.New("no ENR")
}

func signedNeighbor(t *testing.T, n *Node, ip string, active bool) *enode.Node {
	t.Helper()
	key, err := crypto.GenerateKey()
	if err != nil {
		t.Fatal(err)
	}
	fork := n.status().ForkID
	if !active {
		fork.Hash[0] ^= 1
	}
	var r enr.Record
	r.SetSeq(2)
	r.Set(enr.IP(net.ParseIP(ip)))
	r.Set(enr.UDP(30303))
	r.Set(enr.TCP(30303))
	r.Set(&ethENR{ForkID: fork})
	r.Set(enr.WithEntry("snap", struct{}{}))
	if err := enode.SignV4(&r, key); err != nil {
		t.Fatal(err)
	}
	nd, err := enode.New(enode.ValidSchemes, &r)
	if err != nil {
		t.Fatal(err)
	}
	return nd
}

func phoneNeighborFixture(t *testing.T) (*Node, *phoneNeighborSource, *enode.Node) {
	t.Helper()
	n := wireNode()
	n.cfg.DNSDiscovery = true
	n.quit = make(chan struct{})
	n.neighbors, n.hints, n.good = loadGoodPeers(""), loadGoodPeers(""), loadGoodPeers("")
	source := signedNeighbor(t, n, "192.0.2.1", true)
	n.neighbors.add(source)
	return n, &phoneNeighborSource{records: make(map[enode.ID]*enode.Node)}, source
}

func TestPhoneNeighborsBoundAndCooldown(t *testing.T) {
	n, d, source := phoneNeighborFixture(t)
	for i := 0; i < 8; i++ {
		nd := signedNeighbor(t, n, "192.0.2.2", true)
		d.nodes = append(d.nodes, nd, nd)
	}
	// Failed lookups must also consume the budget. With no valid replies
	// there is still only one possible source for the next round.
	var r neighborRound
	out := make(chan *enode.Node, 10)
	now := time.Unix(1_700_000_000, 0)
	r.run(n, d, out, now)
	if len(d.sources) != 1 || d.sources[0] != source.ID() || len(d.requests) != 6 {
		t.Fatalf("sources=%v ENR lookups=%d, want one source and six lookups", d.sources, len(d.requests))
	}
	r.run(n, d, out, now.Add(59*time.Second))
	if len(d.sources) != 1 {
		t.Fatal("queried the same source during cooldown")
	}
	r.run(n, d, out, now.Add(time.Minute))
	if len(d.sources) != 2 || len(d.requests) != 8 || len(out) != 0 {
		t.Fatalf("sources=%d lookups=%d queued=%d, want 2, 8, 0", len(d.sources), len(d.requests), len(out))
	}
	for i, id := range d.requests {
		if id != d.nodes[2*i].ID() {
			t.Fatalf("lookup %d repeated or skipped a neighbor", i)
		}
	}
	r.run(n, d, out, now.Add(10*time.Minute))
	if len(d.requests) != 14 || d.requests[8] != d.nodes[0].ID() {
		t.Fatal("expired lookup IDs did not become eligible again")
	}
}

func TestPhoneNeighborsRequireMatchingENR(t *testing.T) {
	n, d, source := phoneNeighborFixture(t)
	// Neighbor packets carry only an identity and an unverified endpoint.
	advertise := func(nd *enode.Node) *enode.Node {
		return enode.NewV4(nd.Pubkey(), net.ParseIP("198.51.100.10"), 30303, 30303)
	}
	valid := signedNeighbor(t, n, "192.0.2.2", true)
	wrongFork := signedNeighbor(t, n, "192.0.2.3", false)
	wrongPeer := signedNeighbor(t, n, "192.0.2.4", true)
	private := signedNeighbor(t, n, "10.0.0.1", true)
	unsigned := advertise(signedNeighbor(t, n, "192.0.2.5", true))
	evicted := signedNeighbor(t, n, "192.0.2.6", true)
	n.evicted[evicted.ID()] = time.Now().Add(time.Hour)
	d.nodes = []*enode.Node{
		nil, source, private, evicted, signedNeighbor(t, n, "100.64.0.1", true),
		advertise(wrongFork), advertise(wrongPeer), advertise(private), unsigned,
		advertise(valid), advertise(valid),
	}
	d.records[wrongFork.ID()] = wrongFork
	d.records[wrongPeer.ID()] = signedNeighbor(t, n, "192.0.2.7", true)
	d.records[private.ID()] = private
	d.records[unsigned.ID()] = unsigned
	d.records[valid.ID()] = valid

	var r neighborRound
	out := make(chan *enode.Node, 10)
	r.run(n, d, out, time.Now())
	if len(d.requests) != 5 || len(out) != 1 {
		t.Fatalf("lookups=%d queued=%d, want 5, 1", len(d.requests), len(out))
	}
	if got := <-out; got.String() != valid.String() {
		t.Fatalf("queued %v instead of the verified record %v", got, valid)
	}
	if hints := n.hints.nodes(); len(hints) != 1 || hints[0].ID() != valid.ID() {
		t.Fatalf("unexpected SNAP hints %v", hints)
	}
	if len(n.neighbors.nodes()) != 2 || len(n.good.nodes()) != 0 || n.ProofPeers() != 0 {
		t.Fatal("only the original source and one unproven candidate should remain")
	}
}

func TestPhoneNeighborsStopDuringLookup(t *testing.T) {
	n, d, _ := phoneNeighborFixture(t)
	d.nodes = []*enode.Node{
		signedNeighbor(t, n, "192.0.2.2", true),
		signedNeighbor(t, n, "192.0.2.3", true),
	}
	d.onLookup = func() {
		if len(d.requests) == 1 {
			close(n.quit)
		}
	}
	var r neighborRound
	r.run(n, d, nil, time.Now())
	if len(d.requests) != 1 {
		t.Fatalf("got %d requests, want discovery to stop after the first lookup", len(d.requests))
	}
}

func TestPhoneWarmBootstrap(t *testing.T) {
	n, _, seed := phoneNeighborFixture(t)
	proved := signedNeighbor(t, n, "192.0.2.14", true)
	n.good.add(proved)
	n.hints.add(proved)
	n.hints.add(seed)
	n.hints.add(signedNeighbor(t, n, "192.168.3.25", true))
	n.hints.add(signedNeighbor(t, n, "100.65.0.2", true))
	got := n.warmBootstrap([]*enode.Node{seed})
	if len(got) != 2 || got[0].ID() != seed.ID() || got[1].ID() != proved.ID() || n.ProofPeers() != 0 {
		t.Fatal("restart must retain bootnodes and unique public hints without trusting old proofs")
	}
	for i := 0; i < maxGoodPeers; i++ {
		n.hints.add(signedNeighbor(t, n, "192.0.2.19", true))
	}
	if got = n.warmBootstrap([]*enode.Node{seed}); len(got) != 1+maxGoodPeers || got[1].ID() != proved.ID() {
		t.Fatal("unbounded cache or no preference for a known provider")
	}
}
