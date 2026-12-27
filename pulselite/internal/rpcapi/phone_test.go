// PulseDroid additions, Apache-2.0.
package rpcapi

import (
	"context"
	"github.com/ethereum/go-ethereum/core/types"
	"strings"
	"testing"
)

func TestPhoneDisallowsBroadcast(t *testing.T) {
	api := NewEthAPI(&Backend{ReadOnly: true})
	if _, err := api.SendRawTransaction(context.Background(), nil); err == nil || !strings.Contains(err.Error(), "read-only") {
		t.Fatal("read-only policy must precede decoding or state checks")
	}
	raw, err := types.NewTx(&types.LegacyTx{}).MarshalBinary()
	if err != nil {
		t.Fatal(err)
	}
	api = NewEthAPI(&Backend{RequireProtected: true})
	if _, err = api.SendRawTransaction(context.Background(), raw); err == nil || !strings.Contains(err.Error(), "chain-protected") {
		t.Fatal("unprotected transaction should be blocked before any state read")
	}
}
