// PulseDroid additions, Apache-2.0.
package main

import (
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/pulsechainlite/pulselite/internal/config"
)

func TestPhoneProfiles(t *testing.T) {
	for _, profile := range []string{"eco", "home"} {
		cfg, err := config.Parse(nil)
		if err != nil {
			t.Fatal(err)
		}
		if err = configurePhone(cfg, profile, "0"); err != nil {
			t.Fatal(err)
		}
		if cfg.RPCAddr != phoneIP || cfg.AuthAddr != phoneIP || cfg.BeaconURL != "http://127.0.0.2:3500" || cfg.MetricsAdr != "127.0.0.2:6060" || cfg.P2PNAT != "none" || len(cfg.RPCCors) > 0 {
			t.Fatal("unsafe bindings or origin settings")
		}
		if cfg.CacheMaxBytes != map[string]uint64{"eco": 256 << 20, "home": 512 << 20}[profile] {
			t.Fatal("wrong cache")
		}
		if configurePhone(cfg, "home", "yes") == nil || configurePhone(cfg, "auto", "") == nil {
			t.Fatal("accepted invalid option")
		}
		cfg.Upstreams = []string{"https://example.invalid"}
		if configurePhone(cfg, profile, "1") == nil {
			t.Fatal("accepted public fallback")
		}
	}
}

func TestPhoneWalletOrigins(t *testing.T) {
	const one = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
	const two = "moz-extension://01234567-abcd-efab-1234-0123456789ab"
	for _, invalid := range []string{"*", "null", "https://hex.com", "https://pulsex.com", one + "/", two + "?test", one + ",", one + ".example", "chrome-extension://1234"} {
		if _, err := parseWalletOrigins(invalid); err == nil {
			t.Fatalf("accepted %q", invalid)
		}
	}
	origins, err := parseWalletOrigins(one + ", " + two)
	if err != nil {
		t.Fatal(err)
	}
	handled := 0
	h := localOnly(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { handled++; w.WriteHeader(200) }), 8545, origins...)
	for _, tc := range []struct {
		verb, origin, path, headers string
		status                      int
	}{
		{"OPTIONS", one, "/", "content-type", 204}, {"POST", one, "/", "", 200},
		{"POST", two, "/", "", 200}, {"OPTIONS", one, "/", "Content-Type, Authorization", 403},
		{"OPTIONS", "https://hex.com", "/", "content-type", 403},
		{"POST", "https://pulsex.com", "/", "", 403},
		{"GET", one, "/dashboard", "", 403}, {"POST", one, "/api/status", "", 403},
		{"POST", two + ".invalid", "/", "", 403},
	} {
		r := httptest.NewRequest(tc.verb, "http://127.0.0.2:8545"+tc.path, nil)
		r.Header.Set("Origin", tc.origin)
		r.Header.Set("Access-Control-Request-Method", "POST")
		r.Header.Set("Access-Control-Request-Headers", tc.headers)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		allowed := w.Header().Get("Access-Control-Allow-Origin")
		if w.Code != tc.status || (tc.status < 300 && allowed != tc.origin) || (tc.status >= 400 && allowed != "") {
			t.Fatalf("%+v => %d %q", tc, w.Code, allowed)
		}
	}
	if handled != 2 {
		t.Fatalf("%d RPC calls", handled)
	}
}

func TestPhoneHostAndOrigin(t *testing.T) {
	h := localOnly(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(200) }), 8545)
	for _, tc := range []struct {
		host, origin string
		code         int
	}{
		{"127.0.0.2:8545", "", 200},
		{"127.0.0.1:8545", "http://127.0.0.1:8545", 200},
		{"localhost:8545", "", 200},
		{"127.0.0.2:8545", "https://example.invalid", 403},
		{"example.invalid:8545", "", 403},
		{"192.168.1.1:8545", "", 403},
		{"127.0.0.2:9000", "", 403},
	} {
		r := httptest.NewRequest("POST", "http://"+tc.host+"/", nil)
		r.Header.Set("Origin", tc.origin)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != tc.code {
			t.Fatalf("%v got %d", tc, w.Code)
		}
	}
}
