// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"errors"
	"net/netip"
	"strconv"
	"strings"

	"github.com/ethereum/go-ethereum/p2p/enode"
)

// parsePhonePeers accepts at most two explicitly configured peer identities.
// Validate the address before parsing the enode. No DNS names, credentials or
// extra URL components are allowed. Never include the input in an error.
func parsePhonePeers(raw string) ([]*enode.Node, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return nil, nil
	}
	if strings.Count(raw, ",") > 1 {
		return nil, errors.New("at most two preferred peers are supported")
	}
	invalid := errors.New("preferred peer must be an enode URL with a numeric unicast IP and TCP port")
	var peers []*enode.Node
	for _, entry := range strings.Split(raw, ",") {
		entry = strings.TrimSpace(entry)
		rest, ok := strings.CutPrefix(entry, "enode://")
		key, endpoint, at := strings.Cut(rest, "@")
		if !ok || !at || len(key) != 128 {
			return nil, invalid
		}
		address, query, hasQuery := strings.Cut(endpoint, "?")
		ap, err := netip.ParseAddrPort(address)
		if err != nil || ap.Port() == 0 || ap.Addr().Zone() != "" || !ap.Addr().Unmap().IsGlobalUnicast() {
			return nil, invalid
		}
		if hasQuery {
			// A zero UDP port is valid for a static, TCP-only peer.
			port, ok := strings.CutPrefix(query, "discport=")
			if _, err := strconv.ParseUint(port, 10, 16); !ok || err != nil {
				return nil, invalid
			}
		}
		nd, err := enode.ParseV4(entry)
		if err != nil || nd.Hostname() != "" || nd.IPAddr().Unmap() != ap.Addr().Unmap() || nd.TCP() != int(ap.Port()) {
			return nil, invalid
		}
		for _, other := range peers {
			if nd.ID() == other.ID() || (nd.IPAddr().Unmap() == other.IPAddr().Unmap() && nd.TCP() == other.TCP()) {
				return nil, errors.New("preferred peers must have distinct identities and TCP endpoints")
			}
		}
		peers = append(peers, nd)
	}
	return peers, nil
}

// StaticNodes is fixed before the server starts. Identity matching is
// independent of the address a peer uses to initiate a connection.
func (n *Node) isPreferred(id enode.ID) bool {
	if n == nil || n.srv == nil {
		return false
	}
	for _, nd := range n.srv.StaticNodes {
		if nd != nil && nd.ID() == id {
			return true
		}
	}
	return false
}
