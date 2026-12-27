// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"context"
	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/eth/protocols/eth"
	"github.com/ethereum/go-ethereum/eth/protocols/snap"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/ethereum/go-ethereum/p2p/enode"
	"github.com/pulsechainlite/pulselite/internal/testutil"
	"net"
	"testing"
	"time"
)

func TestPhoneStandbyProofAndFailover(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	tc := testutil.NewChain(1)
	defer tc.DB.Close()
	defer tc.TrieDB.Close()
	key := crypto.Keccak256Hash(tc.Sender.Bytes())
	h := tc.Genesis.Header()
	proof, err := (&fakePeer{c: tc}).AccountRange(context.Background(), h.Root, key)
	if err != nil {
		t.Fatal(err)
	}
	n.cfg.ProbeAccount = tc.Sender
	n.cfg.Head = func() *types.Header { return h }
	reply := func(msg p2p.Msg) (uint64, any) {
		var req snap.GetAccountRangePacket
		if msg.Code != snap.GetAccountRangeMsg || msg.Decode(&req) != nil || req.Root != h.Root || req.Origin != key || req.Limit != key {
			t.Error("standby must use the fixed readiness account and the local head")
			return 0, nil
		}
		return snap.AccountRangeMsg, &snap.AccountRangePacket{ID: req.ID, Accounts: proof.Accounts, Proof: proof.Proof}
	}
	first := connectPeerOn(t, n, 1, true, eth.ETH69, nil, reply)
	if _, err := n.AccountRange(fetchCtx(t), h.Root, key); err != nil {
		t.Fatal(err)
	}
	connectPeerOn(t, n, 2, true, eth.ETH69, nil, snapReply(func(code, id uint64) (uint64, any) {
		return snap.AccountRangeMsg, &snap.AccountRangePacket{ID: id, Proof: proof.Proof}
	}))
	n.checkStandby(time.Now())
	if n.ProofPeers() != 1 || n.PeerDiagnostics()["rejectedReplies"] != 1 {
		t.Fatal("unverified standby was accepted")
	}
	connectPeerOn(t, n, 3, true, eth.ETH69, nil, reply)
	n.checkStandby(time.Now())
	if n.ProofPeers() != 2 {
		t.Fatal("replacement unavailable")
	}
	before := n.PeerDiagnostics()["accountAttempts"]
	n.checkStandby(time.Now())
	if n.PeerDiagnostics()["accountAttempts"] != before {
		t.Fatal("continued probing despite two providers")
	}
	first.close()
	waitFor(t, "loss of primary", func() bool { return n.ProofPeers() == 1 })
	if _, err := n.AccountRange(fetchCtx(t), h.Root, key); err != nil {
		t.Fatal(err)
	}
	if n.PeerDiagnostics()["validProofs"] != 3 {
		t.Fatal("reading from backup did not verify")
	}
}

func TestPhoneProofBeforePromotion(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	tc := testutil.NewChain(1)
	fp := &fakePeer{c: tc}
	root := tc.Genesis.Root()
	key := crypto.Keccak256Hash(tc.Sender.Bytes())
	proof, err := fp.AccountRange(context.Background(), root, key)
	if err != nil || len(proof.Accounts) == 0 || proof.Accounts[0].Hash != key {
		t.Fatalf("fixture %v", err)
	}
	absent, err := fp.AccountRange(context.Background(), root, common.Hash{})
	if err != nil || checkAccountProof(root, common.Hash{}, absent) != nil {
		t.Fatalf("absent proof: %v", err)
	}
	if checkAccountProof(common.Hash{}, key, proof) == nil {
		t.Fatal("wrong root accepted")
	}
	forged := &snap.AccountRangePacket{Proof: proof.Proof}
	if checkAccountProof(root, key, forged) == nil {
		t.Fatal("omitted leaf accepted")
	}
	connectPeer(t, n, 1, true, nil, snapReply(func(code, id uint64) (uint64, any) {
		return snap.AccountRangeMsg, &snap.AccountRangePacket{ID: id, Proof: proof.Proof}
	}))
	if _, err := n.AccountRange(fetchCtx(t), root, key); err == nil || n.hasProof(time.Now()) {
		t.Fatal("malformed response promoted")
	}
	connectPeer(t, n, 2, true, nil, snapReply(func(code, id uint64) (uint64, any) {
		return snap.AccountRangeMsg, &snap.AccountRangePacket{ID: id, Proof: proof.Proof, Accounts: proof.Accounts}
	}))
	if _, err := n.AccountRange(fetchCtx(t), root, key); err != nil || !n.hasProof(time.Now()) {
		t.Fatalf("verified response not promoted: %v", err)
	}
	if n.hasProof(time.Now().Add(3 * time.Minute)) {
		t.Fatal("stale proof counted")
	}
}

func TestPhoneRecoveryOfflineAndShutdown(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	n.good = loadGoodPeers("")
	n.quit = make(chan struct{})
	n.dialMix = enode.NewFairMix(0)
	a := testEnode(t, 30303)
	nd := enode.NewV4(a.Pubkey(), net.IPv4(192, 0, 2, 7), 30303, 30303)
	n.good.add(nd)
	n.good.add(testEnode(t, 30304)) // private address, never replay
	now := time.Now()
	n.forgetUnconnected(map[enode.ID]time.Time{nd.ID(): now.Add(-time.Hour)}, now)
	if len(n.good.nodes()) != 2 {
		t.Fatal("outage erased saved peers")
	}
	n.startRecovery(nil)
	done := make(chan *enode.Node, 1)
	go func() {
		if n.dialMix.Next() {
			done <- n.dialMix.Node()
		}
	}()
	defer func() { close(n.quit); n.dialMix.Close(); n.workers.Wait() }()
	select {
	case got := <-done:
		if got.ID() != nd.ID() {
			t.Fatal("wrong recovery candidate")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("no saved peer replayed")
	}
	n.ban(nd.ID(), time.Minute)
	i := 0
	if n.nextSaved(&i) != nil {
		t.Fatal("replayed banned peer")
	}
}
