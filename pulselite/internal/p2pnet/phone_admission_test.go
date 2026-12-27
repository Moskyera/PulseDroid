// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"testing"
	"time"

	"github.com/ethereum/go-ethereum/eth/protocols/eth"
	"github.com/ethereum/go-ethereum/eth/protocols/snap"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/ethereum/go-ethereum/p2p/enode"
)

// NewPeer populates RunningCap from the supplied caps. A local message
// pipe marks a registered protocol without making a network connection.
func admissionPeer(t *testing.T, id byte, version uint, withSnap bool) *peer {
	t.Helper()
	caps := []p2p.Cap{{Name: eth.ProtocolName, Version: version}}
	if withSnap {
		caps = append(caps, p2p.Cap{Name: snap.ProtocolName, Version: snap.SNAP1})
	}
	p := p2p.NewPeer(enode.ID{id}, "trial", caps)
	rw, _ := p2p.MsgPipe()
	t.Cleanup(func() { rw.Close() })
	pp := &peer{id: p.ID().String(), p: p, ethRW: rw, connected: time.Now()}
	pp.ethVer.Store(uint32(version))
	if withSnap {
		pp.snapRW = rw
	}
	return pp
}

func TestPhoneAdmissionIndependentQuotas(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	for i := 0; i < maxEthOnly; i++ {
		pp := admissionPeer(t, byte(i+1), eth.ETH69, false)
		if !n.admitHistoryOrTrial(pp.p, eth.ETH69) {
			t.Fatalf("refused history peer %d before the limit", i+1)
		}
		n.peers[pp.id] = pp
	}
	for _, version := range []uint{eth.ETH68, eth.ETH69} {
		if n.admitHistoryOrTrial(admissionPeer(t, 10, version, false).p, version) {
			t.Fatalf("allowed an extra history peer on eth/%d", version)
		}
	}
	var trial *peer
	for i := 0; i < 4; i++ {
		trial = admissionPeer(t, byte(20+i), eth.ETH68, true)
		if !n.admitHistoryOrTrial(trial.p, eth.ETH68) {
			t.Fatalf("history peers prevented trial %d", i+1)
		}
		n.peers[trial.id] = trial
	}
	extra := admissionPeer(t, 30, eth.ETH68, true)
	if n.admitHistoryOrTrial(extra.p, eth.ETH68) {
		t.Fatal("allowed a fifth unproven trial")
	}
	if !n.admitHistoryOrTrial(admissionPeer(t, 31, eth.ETH69, true).p, eth.ETH69) {
		t.Fatal("trial quota blocked an eth/69 snap peer")
	}
	if !n.admitHistoryOrTrial(trial.p, eth.ETH68) {
		t.Fatal("candidate counted against its own quota")
	}
	trial.served.Store(time.Now().UnixNano())
	if n.admitHistoryOrTrial(extra.p, eth.ETH68) {
		t.Fatal("a response without a verified proof released a trial slot")
	}
	trial.proved.Store(time.Now().UnixNano())
	if !n.admitHistoryOrTrial(extra.p, eth.ETH68) {
		t.Fatal("verified peer still consumes a trial slot")
	}
}

func TestPhoneAdmissionHandshakeOrder(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	for i := 0; i < 4; i++ {
		pp := admissionPeer(t, byte(i+1), eth.ETH68, true)
		pp.ethRW = nil // snap registered before the eth handshake
		n.peers[pp.id] = pp
	}
	if e, s := n.PeerCount(); e != 0 || s != 0 {
		t.Fatal("half-open connections counted for mobile readiness")
	}
	if !n.admitHistoryOrTrial(admissionPeer(t, 11, eth.ETH68, true).p, eth.ETH68) {
		t.Fatal("pending eth handshakes consumed trial slots")
	}
	for i := 0; i < 4; i++ {
		pp := admissionPeer(t, byte(20+i), eth.ETH68, true)
		pp.snapRW = nil // eth handshake finished first, snap already negotiated
		n.peers[pp.id] = pp
	}
	if n.admitHistoryOrTrial(admissionPeer(t, 31, eth.ETH68, true).p, eth.ETH68) {
		t.Fatal("negotiated snap peers escaped the trial quota")
	}
	if !n.admitHistoryOrTrial(admissionPeer(t, 32, eth.ETH68, false).p, eth.ETH68) {
		t.Fatal("trial peers consumed the independent history quota")
	}
}

func TestPhoneAdmissionEcoReserve(t *testing.T) {
	n := wireNode()
	n.cfg.DNSDiscovery = true
	n.cfg.MaxPeers = 16
	for i := 20; i < 23; i++ {
		h := admissionPeer(t, byte(i), eth.ETH69, false)
		if !n.admitHistoryOrTrial(h.p, eth.ETH69) {
			t.Fatal("declined a free history slot")
		}
		n.peers[h.id] = h
	}
	if n.admitHistoryOrTrial(admissionPeer(t, 24, eth.ETH69, false).p, eth.ETH69) {
		t.Fatal("history consumed a reserved standby slot")
	}
	for i := 1; i <= 3; i++ {
		pp := admissionPeer(t, byte(i), eth.ETH68, true)
		if !n.admitHistoryOrTrial(pp.p, eth.ETH68) {
			t.Fatal("declined a free trial slot")
		}
		n.peers[pp.id] = pp
	}
	p := admissionPeer(t, 11, eth.ETH68, true)
	if n.admitHistoryOrTrial(p.p, eth.ETH68) {
		t.Fatal("filled the reserved Eco slot")
	}
	n.good = loadGoodPeers("")
	n.good.add(p.p.Node())
	if !n.admitHistoryOrTrial(p.p, eth.ETH68) {
		t.Fatal("blocked a saved state peer")
	}
}

func TestPhoneAdmissionLegacyPolicy(t *testing.T) {
	n := wireNode()
	for i := 0; i < maxEthOnly; i++ {
		pp := admissionPeer(t, byte(i+1), eth.ETH68, false)
		n.peers[pp.id] = pp
	}
	if n.admitHistoryOrTrial(admissionPeer(t, 20, eth.ETH68, true).p, eth.ETH68) {
		t.Fatal("mobile trial policy leaked into the default mode")
	}
	if !n.admitHistoryOrTrial(admissionPeer(t, 21, eth.ETH69, true).p, eth.ETH69) {
		t.Fatal("default mode rejected an eth/69 snap peer")
	}
}
