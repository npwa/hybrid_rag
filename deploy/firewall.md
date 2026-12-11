# Firewall for the MCP and console ports (team_rag)

Not applied by any script: the owner runs these with `sudo`, after checking the interface and addresses.
Names below are placeholders; keep the real addresses in `config/local.env`, not in this repository.

Goal: each instance's MCP port is reachable **only from its own gateway VM**, the consoles only on loopback
(or through the VPN), and the VPN subnet reaches neither the MCP ports, Ollama (11434) nor SSH.

```bash
# ufw example (default policy: deny incoming)
sudo ufw default deny incoming
sudo ufw allow from <personal-gateway-vm-ip> to any port 8200 proto tcp     # personal instance
sudo ufw allow from <customer-gateway-vm-ip> to any port 8201 proto tcp     # customer instance
# Ollama stays local; the gateway VMs reach it only if they must (each has its own rule, never the VPN subnet)
sudo ufw allow from <customer-gateway-vm-ip> to any port 11434 proto tcp    # only if the VM runs the model here
sudo ufw deny  from <vpn-subnet> to any port 8200,8201,11434,22 proto tcp
# console ports (8300, 8301...) are bound to 127.0.0.1; the VPN path is added in phase 5, not here
sudo ufw status numbered
```

Check from the gateway VM: `curl -s -o /dev/null -w '%{http_code}\n' http://<desktop>:8201/mcp` must print `401`
(reachable, token required). From any other host it must time out. Run the check after every firewall change.
The token (`config/mcp_tokens.txt`) is the second gate, not a replacement for the firewall.
