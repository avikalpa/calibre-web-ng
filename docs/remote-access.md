# Your library from anywhere, without exposing it

A library you host yourself is private by default, which also means it is unreachable once you
leave the house. You do not have to put it on the public internet to fix that. A mesh VPN such as
[Tailscale](https://tailscale.com) gives your own devices (phone, laptop, tablet,
e-reader) a private network that follows them. Your library keeps no public address; only devices
you have signed in can reach it. Tailscale has a free personal tier at the time of writing; check
its current terms.

Two ways to set it up, both done outside Calibre-Web NG, which has no Tailscale code of its own:

- **Put Tailscale on the server (or on the machine in front of it).** Reach it from anywhere by its
  tailnet name. `tailscale serve` can give that name HTTPS with a publicly trusted certificate,
  which matters below.
- **Put Tailscale on one machine at home and let it advertise your home network** (a subnet
  router). Your devices reach the library by its normal home address from anywhere. On a device
  that is itself on that home network, turn off route acceptance (`--accept-routes=false`) or it can
  pull its own home traffic into the tunnel.

Two requirements to know about:

- **HTTPS with a real certificate.** The Ink Away provider only talks HTTPS and verifies the
  certificate against the reader's built-in certificate authorities, so a private certificate
  authority or plain HTTP will not work. A `tailscale serve` name or a certificate for your own
  domain does.
- **Use of an HTTP proxy breaks Ink Away sync.** If KOReader has an HTTP proxy configured, the
  provider refuses to run. That rules out Tailscale's userspace/proxy mode on a reader; it needs the
  normal network-interface mode.

Phones and laptops are straightforward: install the Tailscale app and sign in. Always-on VPNs can
cost battery, especially on Android, so many people turn it on only when away from home. An
e-reader is harder: on a Kobo it should be off at home and stop when the Wi-Fi goes. The
[Kobo agent skill](https://github.com/avikalpa/kobo-agent-skill) has tested instructions for that.
