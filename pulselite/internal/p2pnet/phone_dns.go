// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"context"
	"net"
	"strings"
)

type phoneResolver struct{}

// Some DNS paths expose the zone-file separator between quoted strings in
// a long TXT value. Decode only that framing in PulseChain branch/leaf records.
// Go-Pulse still verifies every entry against the signed tree, plus the ENR.
func decodeTXT(name, value string) string {
	if strings.HasSuffix(strings.ToLower(name), ".all.mainnet.pulsedisco.net") &&
		(strings.HasPrefix(value, "enrtree-branch:") || strings.HasPrefix(value, "enr:")) &&
		len(value) > 256 && value[253:256] == `" "` {
		return value[:253] + value[256:]
	}
	return value
}

func (phoneResolver) LookupTXT(ctx context.Context, name string) ([]string, error) {
	values, err := net.DefaultResolver.LookupTXT(ctx, name)
	for i, value := range values {
		values[i] = decodeTXT(name, value)
	}
	return values, err
}
