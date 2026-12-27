// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"bytes"
	"context"
	"testing"
	"time"

	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/eth/protocols/snap"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/pulsechainlite/pulselite/internal/testutil"
)

func TestPhoneTrieWireAccountAndAbsence(t *testing.T) {
	tc := testutil.NewChain(1)
	fp := &fakePeer{c: tc}
	root := tc.Genesis.Root()
	for _, sample := range []struct {
		name string
		key  common.Hash
		want int
	}{
		{"present", crypto.Keccak256Hash(tc.Sender.Bytes()), 1},
		{"absent", common.Hash{}, 0},
	} {
		t.Run(sample.name, func(t *testing.T) {
			n := wireNode()
			n.cfg.DNSDiscovery = true
			connectPeer(t, n, 1, true, nil, func(msg p2p.Msg) (uint64, any) {
				var req snap.GetTrieNodesPacket
				if msg.Code != snap.GetTrieNodesMsg || msg.Decode(&req) != nil || req.Root != root ||
					len(req.Paths) != 13 || req.Bytes == 0 || req.Bytes > 64<<10 {
					return 0, nil
				}
				for i, p := range req.Paths {
					if len(p) != 1 || !bytes.Equal(p[0], compactPath(keyNibbles(sample.key[:])[:i])) {
						return 0, nil
					}
				}
				nodes, err := fp.TrieNodes(context.Background(), req.Root, req.Paths)
				if err != nil {
					return 0, nil
				}
				return snap.TrieNodesMsg, &snap.TrieNodesPacket{ID: req.ID, Nodes: nodes}
			})
			got, err := n.accountByTrie(fetchCtx(t), root, sample.key)
			if err != nil {
				t.Fatal(err)
			}
			if len(got.Accounts) != sample.want || len(got.Proof) == 0 || !n.hasProof(time.Now()) {
				t.Fatalf("accounts=%d proof=%d proved=%v", len(got.Accounts), len(got.Proof), n.hasProof(time.Now()))
			}
			if err := checkAccountProof(root, sample.key, got); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func TestPhoneTrieRejectsBadReplies(t *testing.T) {
	tc := testutil.NewChain(1)
	fp := &fakePeer{c: tc}
	root := tc.Genesis.Root()
	key := crypto.Keccak256Hash(tc.Sender.Bytes())
	nodes, err := fp.TrieNodes(context.Background(), root, phoneAccountPaths(key))
	if err != nil || len(nodes) < 2 {
		t.Fatalf("fixture: %v", err)
	}
	if _, err := accountFromNodes(common.Hash{}, key, &snap.TrieNodesPacket{Nodes: nodes}); err == nil {
		t.Fatal("wrong root accepted")
	}
	for name, invalid := range map[string][][]byte{
		"empty":        nil,
		"placeholders": {nil, nil},
		"missing root": nodes[1:],
		"incomplete":   nodes[:1],
		"extra":        {nodes[0], nodes[0]},
		"oversized":    {make([]byte, phoneTrieMaxNode+1)},
		"too many":     make([][]byte, phoneTrieDepth+2),
	} {
		if _, err := accountFromNodes(root, key, &snap.TrieNodesPacket{Nodes: invalid}); err == nil {
			t.Errorf("%s accepted", name)
		}
	}
	n := wireNode()
	n.cfg.DNSDiscovery = true
	connectPeer(t, n, 1, true, nil, snapReply(func(code, id uint64) (uint64, any) {
		return snap.TrieNodesMsg, &snap.TrieNodesPacket{ID: id, Nodes: nodes[1:]}
	}))
	if _, err := n.accountByTrie(fetchCtx(t), root, key); err == nil || n.hasProof(time.Now()) {
		t.Fatal("incomplete path promoted a peer")
	}
}

func TestPhoneTrieAutomaticFallback(t *testing.T) {
	tc := testutil.NewChain(1)
	fp := &fakePeer{c: tc}
	root, key := tc.Genesis.Root(), crypto.Keccak256Hash(tc.Sender.Bytes())
	n := wireNode()
	n.cfg.DNSDiscovery = true
	connectPeer(t, n, 1, true, nil, func(msg p2p.Msg) (uint64, any) {
		switch msg.Code {
		case snap.GetAccountRangeMsg:
			var q snap.GetAccountRangePacket
			if msg.Decode(&q) != nil {
				return 0, nil
			}
			return snap.AccountRangeMsg, &snap.AccountRangePacket{ID: q.ID}
		case snap.GetTrieNodesMsg:
			var q snap.GetTrieNodesPacket
			if msg.Decode(&q) != nil {
				return 0, nil
			}
			nodes, err := fp.TrieNodes(context.Background(), q.Root, q.Paths)
			if err != nil {
				return 0, nil
			}
			return snap.TrieNodesMsg, &snap.TrieNodesPacket{ID: q.ID, Nodes: nodes}
		}
		return 0, nil
	})
	packet, err := n.AccountRange(fetchCtx(t), root, key)
	if err != nil || checkAccountProof(root, key, packet) != nil || len(packet.Accounts) != 1 || !n.hasProof(time.Now()) {
		t.Fatalf("failed to obtain a verified account from the alternative protocol message: %v", err)
	}
}
