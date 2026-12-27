// PulseDroid additions, Apache-2.0.
package status

import (
	"testing"
	"time"
)

func TestPhoneNeedsActiveProofPeer(t *testing.T) {
	now := time.Now()
	s := &Service{}
	for _, trial := range []struct {
		providers int
		block     uint64
		ready     bool
	}{{0, 999, false}, {1, 999, true}, {1, 1001, false}, {1, 990, false}} {
		doc := readySnapshot(now)
		doc.ProofPeers = &trial.providers
		doc.Probe.Block = trial.block
		s.evaluate(doc, now)
		if doc.Ready != trial.ready {
			t.Fatalf("unexpected readiness with %d active proof peers at %d", trial.providers, trial.block)
		}
	}
}
