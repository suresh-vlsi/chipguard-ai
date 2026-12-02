# CHIPGUARD AI Dashboard

A dark EDA-style browser console that drives the existing CHIPGUARD CLI. It uses only Python's standard library; no Streamlit, Node, hosted API or paid service is required.

## Start on WSL

From the repository root:

```bash
source .venv/bin/activate
export CHIPGUARD_DEMO_PASSWORD='replace-with-a-long-unique-password'
python dashboard/server.py
```

Open `http://127.0.0.1:8501`. The browser will request Basic Authentication; username is `demo` and password is the value you set. Keep the terminal open.

The server binds to localhost by default. Only fixed catalogued design/bug IDs and the `replay` or `ollama` backend are accepted. It does not accept arbitrary shell commands, user uploads, or user-supplied RTL paths. Replay uses recorded agent decisions and is not live model reasoning. Ollama is disabled by default on the shareable demo server. To enable it for your own private session only, set `CHIPGUARD_DEMO_ALLOW_OLLAMA=1` before starting; Ollama mode invokes the local model if it is installed and running. Keep it disabled when sharing publicly.

## Temporary live URL (Cloudflare Quick Tunnel)

Use a second WSL terminal. Keep the dashboard terminal running. Install `cloudflared` from Cloudflare's official Ubuntu package repository:

```bash
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update
sudo apt-get install -y cloudflared
cloudflared --version
```

Official instructions: <https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/>.

Then run:

```bash
cloudflared tunnel --url http://localhost:8501
```

Copy the `https://....trycloudflare.com` URL from the terminal and open it in a private/incognito browser to verify the login prompt. Share the URL publicly only if you are comfortable sharing the dashboard password with intended viewers; otherwise share the password privately. Stop the tunnel with Ctrl+C when finished. The URL is temporary, changes on a new run and is not intended for production uptime. Anyone who has both the URL and password can use the demo.

For a reviewer-only demo, Cloudflare Quick Tunnels also support email allow-list authentication on current `cloudflared` versions:

```bash
cloudflared tunnel --url http://localhost:8501 --allowed-mail your-reviewer@example.com
```

Replace the email with the reviewer's address. This requires the reviewer to complete email one-time-PIN verification.

## Permanent GitHub Pages site

The `site/` folder contains the static project page. It currently links to `https://github.com/suresh-vlsi/chipguard-ai`; if you create the repository with another name, update that link in `site/index.html`. Add a video link after you have recorded one.

Push the project to the `main` branch. In GitHub, open **Settings → Pages → Build and deployment → Source** and select **GitHub Actions**. The included `.github/workflows/pages.yml` publishes `site/` automatically. The page URL appears in the Pages settings and the Actions deployment. See GitHub's official workflow guide: <https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages>.

## Safety

This is a portfolio demo, not a production service. Keep the server on localhost, set a unique password, use only the bundled examples, do not expose your WSL shell, and stop the tunnel after the demonstration. Review every generated patch before using it in a real design.
