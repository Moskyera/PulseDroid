// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"strings"
	"testing"

	"github.com/ethereum/go-ethereum/params"
)

func TestPhoneTXT(t *testing.T) {
	const domain = "example.all.mainnet.pulsedisco.net"
	tree := params.KnownDNSNetwork(params.MainnetGenesisHash, 369, "all")
	if !strings.HasSuffix(tree, "@all.mainnet.pulsedisco.net") {
		t.Fatal("missing PulseChain tree")
	}
	for _, prefix := range []string{"enrtree-branch:", "enr:"} {
		p := prefix + strings.Repeat("X", 253-len(prefix))
		framed := p + `" "ABCDE`
		plain := p + "ABCDE"
		if decodeTXT(domain, framed) != plain || decodeTXT(domain, plain) != plain {
			t.Fatal(prefix)
		}
		if decodeTXT("other.invalid", framed) != framed || decodeTXT(domain, p+"!ABCDE") != p+"!ABCDE" {
			t.Fatal("unexpected rewrite")
		}
	}
	root := "enrtree-root:v1 " + strings.Repeat("A", 237) + `" "sig=`
	if decodeTXT(domain, root) != root {
		t.Fatal("must not change the root record")
	}
}
