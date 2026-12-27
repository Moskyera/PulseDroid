// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"net"
	"testing"

	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/p2p/enode"
	"github.com/ethereum/go-ethereum/p2p/enr"
)

func TestPhoneSignedDiscoveryHints(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	n.hints, n.good = loadGoodPeers(""), loadGoodPeers("")
	makeRecord := func(ip string, active, advertised bool) *enode.Node {
		t.Helper()
		k, err := crypto.GenerateKey()
		if err != nil {
			t.Fatal(err)
		}
		var r enr.Record
		r.SetSeq(1)
		r.Set(enr.IP(net.ParseIP(ip)))
		r.Set(enr.TCP(30303))
		e := &ethENR{ForkID: n.status().ForkID}
		if !active {
			e.ForkID.Hash[0] ^= 1
		}
		r.Set(e)
		if advertised {
			r.Set(enr.WithEntry("snap", struct{}{}))
		}
		if err := enode.SignV4(&r, k); err != nil {
			t.Fatal(err)
		}
		nd, err := enode.New(enode.ValidSchemes, &r)
		if err != nil {
			t.Fatal(err)
		}
		return nd
	}
	if n.discoveredCandidate(makeRecord("10.0.0.2", true, true)) || n.discoveredCandidate(makeRecord("192.0.2.10", false, true)) {
		t.Fatal("auto-discovery accepted private or wrong-fork candidate")
	}
	if !n.discoveredCandidate(makeRecord("192.0.2.8", true, false)) || len(n.hints.nodes()) != 0 {
		t.Fatal("ordinary peers must be eligible but do not earn a retry hint")
	}
	snap := makeRecord("192.0.2.9", true, true)
	if !n.discoveredCandidate(snap) || len(n.hints.nodes()) != 1 || len(n.good.nodes()) != 0 || n.ProofPeers() != 0 {
		t.Fatal("an advertised SNAP entry is a hint only")
	}
	i := 0
	if nd := n.nextSaved(&i); nd == nil || nd.ID() != snap.ID() {
		t.Fatal("candidate never retried")
	}
}
