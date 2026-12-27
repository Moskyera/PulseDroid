// SPDX-License-Identifier: LGPL-3.0-or-later
// PulseDroid addition to the vendored Go-Pulse discovery package.

package discover

import (
	"crypto/rand"

	"github.com/ethereum/go-ethereum/p2p/discover/v4wire"
	"github.com/ethereum/go-ethereum/p2p/enode"
)

// PulseNeighbors performs one ordinary discv4 FINDNODE at a known member
// of the chain. Callers must still obtain and check each neighbor's ENR.
func (t *UDPv4) PulseNeighbors(n *enode.Node) ([]*enode.Node, error) {
	addr, ok := n.UDPEndpoint()
	if !ok {
		return nil, errNoUDPEndpoint
	}
	var target v4wire.Pubkey
	rand.Read(target[:])
	return t.findnode(n.ID(), addr, target)
}

// TableInitialized reports whether the initial refresh has finished and
// the table is ready to consider inbound contacts. It never waits.
func (t *UDPv4) TableInitialized() bool {
	return t.tab.isInitDone()
}
