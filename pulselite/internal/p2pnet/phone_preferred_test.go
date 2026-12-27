// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"strings"
	"testing"

	"github.com/ethereum/go-ethereum/p2p"
	"github.com/ethereum/go-ethereum/p2p/enode"
)

func TestPhonePreferredPeers(t *testing.T) {
	if peers, err := parsePhonePeers("  "); err != nil || len(peers) != 0 {
		t.Fatal("empty preference must leave automatic discovery unchanged")
	}
	a, b := testEnode(t, 30303), testEnode(t, 30304)
	prefix, _, _ := strings.Cut(b.URLv4(), "@")
	peers, err := parsePhonePeers(" " + a.URLv4() + "?discport=0, " + prefix + "@[fd00::2]:65535?discport=30301 ")
	if err != nil || len(peers) != 2 {
		t.Fatalf("valid preferred peers rejected: %v", err)
	}
	if peers[0].ID() != a.ID() || peers[0].UDP() != 0 || peers[1].ID() != b.ID() ||
		peers[1].TCP() != 65535 || peers[1].UDP() != 30301 {
		t.Fatal("peer order, identity or ports changed")
	}
	if peers, err := parsePhonePeers(prefix + "@192.0.2.3:1"); err != nil || len(peers) != 1 || peers[0].UDP() != 1 {
		t.Fatal("valid public address or default discovery port rejected")
	}
	n := &Node{srv: &p2p.Server{Config: p2p.Config{StaticNodes: append(peers, nil)}}}
	if !n.isPreferred(a.ID()) || !n.isPreferred(b.ID()) || n.isPreferred(enode.ID{}) ||
		(*Node)(nil).isPreferred(a.ID()) || (&Node{}).isPreferred(a.ID()) {
		t.Fatal("unexpected preferred identity match")
	}
}

func TestPhonePreferredRejectsInvalidInput(t *testing.T) {
	a, b, c := testEnode(t, 30303).URLv4(), testEnode(t, 30304).URLv4(), testEnode(t, 30305).URLv4()
	prefix, _, _ := strings.Cut(a, "@")
	bad := []string{
		",", a + ",", "," + a, a + "," + b + "," + c, a + "," + a,
		a + "," + prefix + "@10.0.1.1:30301", a + "," + strings.Replace(b, ":30304", ":30303", 1),
		"enr:abc", prefix, strings.Replace(a, "enode:", "https:", 1),
		"enode://" + strings.Repeat("x", 128) + "@10.1.1.1:30303",
		prefix + ":private@10.1.1.1:30303", a + "/path", a + "#fragment",
		a + "?", a + "?x=private", a + "?discport=123&discport=4", a + "?discport=12&x=3",
		a + "?discport=", a + "?discport=-1", a + "?discport=65536",
	}
	for _, host := range []string{"127.0.0.2", "[::1]", "[::ffff:127.0.0.1]", "0.0.0.0", "[::]",
		"255.255.255.255", "224.1.1.1", "169.254.1.2", "[fe80::1%25eth0]", "private.example", "localhost"} {
		bad = append(bad, prefix+"@"+host+":30303")
	}
	for _, port := range []string{"", "0", "65536", "abc", "-1"} {
		bad = append(bad, prefix+"@10.1.1.1:"+port)
	}
	for i, raw := range bad {
		peers, err := parsePhonePeers(raw)
		if err == nil || len(peers) != 0 {
			t.Errorf("case %d accepted invalid preferences", i)
		} else if strings.Contains(err.Error(), prefix) || strings.Contains(err.Error(), "private") {
			t.Errorf("case %d disclosed input", i)
		}
	}
}
