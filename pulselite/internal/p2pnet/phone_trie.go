// PulseDroid additions, Apache-2.0.
package p2pnet

import (
	"context"
	"errors"
	"time"

	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
	"github.com/ethereum/go-ethereum/crypto"
	"github.com/ethereum/go-ethereum/eth/protocols/snap"
	"github.com/ethereum/go-ethereum/ethdb/memorydb"
	"github.com/ethereum/go-ethereum/p2p"
	"github.com/ethereum/go-ethereum/rlp"
	"github.com/ethereum/go-ethereum/trie"
)

const (
	phoneTrieDepth   = 12
	phoneTrieMaxNode = 4096
)

// Account trie nodes need no snapshot iterator on the serving peer. Ask
// only for the root and a bounded prefix of the requested account path.
func phoneAccountPaths(key common.Hash) []snap.TrieNodePathSet {
	nibbles := keyNibbles(key[:])
	paths := make([]snap.TrieNodePathSet, phoneTrieDepth+1)
	for i := range paths {
		paths[i] = snap.TrieNodePathSet{compactPath(nibbles[:i])}
	}
	return paths
}

// Record only nodes traversed by the library verifier. A reply can have
// empty placeholders at prefixes that don't end on a node.
type accountPathDB struct {
	*memorydb.Database
	used [][]byte
}

func (db *accountPathDB) Get(key []byte) ([]byte, error) {
	b, err := db.Database.Get(key)
	if err == nil {
		db.used = append(db.used, b)
	}
	return b, err
}

func accountFromNodes(root, key common.Hash, packet *snap.TrieNodesPacket) (*snap.AccountRangePacket, error) {
	if packet == nil || len(packet.Nodes) == 0 {
		return nil, errEmpty
	}
	if len(packet.Nodes) > phoneTrieDepth+1 {
		return nil, errors.New("too many account trie nodes")
	}
	db := &accountPathDB{Database: memorydb.New()}
	count := 0
	for _, blob := range packet.Nodes {
		if len(blob) == 0 {
			continue
		}
		if len(blob) > phoneTrieMaxNode {
			return nil, errors.New("oversized account trie node")
		}
		if err := db.Put(crypto.Keccak256(blob), blob); err != nil {
			return nil, err
		}
		count++
	}
	if count == 0 {
		return nil, errEmpty
	}
	value, err := trie.VerifyProof(root, key[:], db)
	if err != nil {
		return nil, err
	}
	if len(db.used) != count {
		return nil, errors.New("extraneous account trie nodes")
	}
	out := &snap.AccountRangePacket{ID: packet.ID, Proof: db.used}
	if value == nil {
		return out, nil // proven absence, never inferred from an empty reply
	}
	var acc types.StateAccount
	if err := rlp.DecodeBytes(value, &acc); err != nil {
		return nil, err
	}
	if acc.Balance == nil || len(acc.CodeHash) != common.HashLength {
		return nil, errors.New("invalid account trie leaf")
	}
	out.Accounts = []*snap.AccountData{{Hash: key, Body: types.SlimAccountRLP(acc)}}
	return out, nil
}

func (n *Node) accountByTrie(ctx context.Context, root, key common.Hash) (*snap.AccountRangePacket, error) {
	ctx, cancel := context.WithTimeout(ctx, 3*time.Second)
	defer cancel()
	paths := phoneAccountPaths(key)
	convert := func(v any) (*snap.AccountRangePacket, error) {
		packet, err := as[*snap.TrieNodesPacket](v)
		if err != nil {
			return nil, err
		}
		return accountFromNodes(root, key, packet)
	}
	res, err := n.request(ctx, "account", true, snap.TrieNodesMsg, 1500*time.Millisecond, 4,
		func(rw p2p.MsgReadWriter, id uint64) error {
			return p2p.Send(rw, snap.GetTrieNodesMsg, &snap.GetTrieNodesPacket{
				ID: id, Root: root, Paths: paths, Bytes: uint64(len(paths) * phoneTrieMaxNode),
			})
		}, func(v any) error {
			_, err := convert(v)
			return err
		})
	if err != nil {
		return nil, err
	}
	// Multiple checks may run concurrently. Convert only the selected
	// response again rather than sharing a mutable result between peers.
	return convert(res)
}
