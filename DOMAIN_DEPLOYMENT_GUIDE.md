# Domain deployment guide

The live application currently uses this Cloudflare Quick Tunnel:

`https://caribbean-specifies-vast-sentence.trycloudflare.com`

That hostname stays valid only while the current `cloudflared` process remains up. It was not restarted during this pass. No domain purchase or DNS change was made.

## Option A — Cloudflare-managed domain

Use this option after the owner confirms they control a domain and the Cloudflare zone.

1. Add the domain to the Cloudflare account that will own the tunnel.
2. Install or reuse `cloudflared` on EC2. Do not delete the current Quick Tunnel until the named tunnel is verified.
3. Run `cloudflared tunnel login`.
4. Create a named tunnel and a DNS CNAME from the chosen hostname to that tunnel.
5. Enable the Cloudflare proxy.
6. Point the named tunnel at `http://127.0.0.1:8000`.
7. Set `INTERACTIQ_PUBLIC_BASE_URL=https://HOSTNAME` in `/home/ubuntu/interactiq/api.env`.
8. Keep `VITE_API_BASE_URL` empty so the UI stays same-origin.
9. Verify DNS, HTTPS, `/api/health`, login, and API routing on the new hostname.
10. The current API does not use WebSockets. If that changes later, confirm Cloudflare WebSocket support on the named tunnel.

Required owner action: provide the domain name and Cloudflare access. Do not switch the public URL until that hostname answers `/api/health`.

## Option B — AWS Elastic IP

Use this option if the owner prefers AWS-managed exposure.

1. Allocate and attach an Elastic IP to `i-0ec087bd1b302eb78`. The current public IP `3.111.30.210` can change after stop/start until an Elastic IP is attached.
2. Review the security group. Open 80 and 443 only after approval.
3. Keep FastAPI bound to `127.0.0.1:8000`. Do not expose port 8000 publicly.
4. Install Nginx as a reverse proxy to localhost:8000.
5. Issue a certificate with Let's Encrypt or another approved CA, and enable renewal.
6. Verify HTTP-to-HTTPS redirect, `/api/health`, login, and report download.

Required owner action: approve Elastic IP attachment and security-group changes. Those are irreversible network changes and were not executed.

## Current decision

Preserve the working Quick Tunnel URL until one of the options above is explicitly authorized.
