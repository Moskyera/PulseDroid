// PulseDroid additions to PulseChain Lite RPC, Apache-2.0.
package main

import (
	"errors"
	"net"
	"net/http"
	"regexp"
	"slices"
	"strconv"
	"strings"

	"github.com/pulsechainlite/pulselite/internal/config"
)

// The ARM64 distribution is linked with -X main.mobileBuild=1. Desktop
// builds and the upstream test suite retain the original server behaviour.
var mobileBuild = "0"

const phoneIP = "127.0.0.2"

func configurePhone(c *config.Config, profile, broadcast string) error {
	if c.Mode != config.ModeRPC || len(c.Upstreams) != 0 || c.UpstreamHybrid || c.ExperimentalValidator {
		return errors.New("PulseDroid requires p2p RPC mode without upstreams")
	}
	if broadcast != "" && broadcast != "0" && broadcast != "1" {
		return errors.New("PD_BROADCAST must be 0 or 1")
	}
	if c.RPCPort < 1024 || c.RPCPort > 65535 {
		return errors.New("invalid RPC port")
	}
	c.RPCAddr, c.AuthAddr, c.AuthPort = phoneIP, phoneIP, 8551
	c.BeaconURL, c.MetricsAdr = "http://"+phoneIP+":3500", phoneIP+":6060"
	c.RPCVHosts, c.RPCCors = []string{"localhost"}, nil
	c.P2PNAT, c.P2PPort = "none", 30303
	c.DiskFailHard = true
	switch profile {
	case "", "eco":
		c.P2PMaxPeers, c.CacheMaxBytes, c.LogsWindow = 16, 256<<20, 512
		c.DiskLimit, c.DiskTotalLimit = 2<<30, 4<<30
	case "home":
		c.P2PMaxPeers, c.CacheMaxBytes, c.LogsWindow = 32, 512<<20, 1024
		c.DiskLimit, c.DiskTotalLimit = 3<<30, 6<<30
	default:
		return errors.New("PD_PROFILE must be eco or home")
	}
	return c.Validate()
}

// The phone and the SSH client use the same local port. An arbitrary
// browser site must not be able to submit RPC calls through that port.
func localOnly(next http.Handler, port int, origins ...string) http.Handler {
	p := strconv.Itoa(port)
	slots := make(chan struct{}, 8)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		host, hp, err := net.SplitHostPort(r.Host)
		if err != nil || hp != p || (host != "127.0.0.1" && host != phoneIP && host != "localhost") {
			http.Error(w, "Loopback Host required", http.StatusForbidden)
			return
		}
		if len(r.Header.Values("Origin")) > 1 {
			http.Error(w, "Multiple origins", http.StatusForbidden)
			return
		}
		if origin := r.Header.Get("Origin"); origin != "" && origin != "http://"+r.Host {
			if r.URL.Path != "/" || !slices.Contains(origins, origin) ||
				(r.Method != http.MethodPost && r.Method != http.MethodOptions) {
				http.Error(w, "Cross-origin RPC disabled", http.StatusForbidden)
				return
			}
			if r.Method == http.MethodOptions {
				if r.Header.Get("Access-Control-Request-Method") != "POST" {
					http.Error(w, "Only POST is allowed", http.StatusForbidden)
					return
				}
				for _, names := range r.Header.Values("Access-Control-Request-Headers") {
					for _, h := range strings.Split(names, ",") {
						if !strings.EqualFold(strings.TrimSpace(h), "Content-Type") {
							http.Error(w, "Unsupported preflight header", http.StatusForbidden)
							return
						}
					}
				}
				w.Header().Set("Access-Control-Allow-Methods", "POST")
				w.Header().Set("Access-Control-Allow-Headers", "Content-Type")
			}
			w.Header().Set("Access-Control-Allow-Origin", origin)
			w.Header().Add("Vary", "Origin")
			if r.Method == http.MethodOptions {
				w.WriteHeader(http.StatusNoContent)
				return
			}
		}
		if r.Method == http.MethodPost && r.URL.Path != "/" {
			http.NotFound(w, r)
			return
		}
		switch r.Method {
		case http.MethodGet, http.MethodHead, http.MethodPost:
		default:
			w.WriteHeader(http.StatusMethodNotAllowed)
			return
		}
		select {
		case slots <- struct{}{}:
			defer func() { <-slots }()
		default:
			http.Error(w, "Busy", http.StatusTooManyRequests)
			return
		}
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		r.Body = http.MaxBytesReader(w, r.Body, 1024*1024)
		next.ServeHTTP(w, r)
	})
}

// Wallet websites should use the wallet's provider. Only an explicitly
// selected extension can contact the endpoint from a foreign origin.
var extensionOrigin = regexp.MustCompile(`^(chrome-extension://[a-p]{32}|moz-extension://[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})$`)

func parseWalletOrigins(raw string) ([]string, error) {
	if raw == "" {
		return nil, nil
	}
	origins := strings.Split(raw, ",")
	for i, v := range origins {
		origins[i] = strings.TrimSpace(v)
		if len(origins) > 4 || !extensionOrigin.MatchString(origins[i]) {
			return nil, errors.New("PD_WALLET_ORIGINS accepts up to four exact wallet extension origins")
		}
	}
	return origins, nil
}
