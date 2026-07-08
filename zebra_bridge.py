#!/usr/bin/env python3
"""
zebra_bridge.py -- Local bridge between the label-printer web page and any
Zebra ZPL printer on your network.

WHAT IT DOES
  1. Starts a tiny web server on http://localhost:8765
  2. Serves location_label_printer.html from the same folder
  3. Listens for POST /print requests from the page (raw ZPL text, plus
     the printer IP/port typed into the page's "Printer IP" field)
  4. Opens a TCP socket straight to that printer on port 9100 and sends
     the ZPL bytes -- no driver, no dialog, no BarTender in the loop.

  The printer address is NOT hard-coded to one machine: the web page sends
  whatever IP is typed in its "Printer IP" box with every print request, so
  the same bridge + page work with any Zebra on your LAN. DEFAULT_PRINTER_IP
  below is only a fallback, used if the page doesn't send one.

ONE-TIME SETUP
  1. Put this file in the SAME folder as location_label_printer.html
  2. (Optional) edit DEFAULT_PRINTER_IP below to your usual printer
  3. Make sure Python 3 is installed (Windows: python.org/downloads,
     tick "Add python.exe to PATH" during install).

EVERY TIME YOU WANT TO PRINT
  Double-click this file (or run:  python zebra_bridge.py  from a terminal).
  A window opens and your browser opens the label page automatically.
  In the page's "Printer IP" box, type the address of whichever Zebra
  you want to print to (it remembers 192.168.2.96 as a suggestion).
  Leave the console window open while you print; closing it stops the bridge.
"""

import http.server
import socketserver
import json
import socket
import threading
import webbrowser
import os
import sys
import ipaddress

# ==================== CONFIGURE ONCE (all optional) ====================
DEFAULT_PRINTER_IP   = "192.168.2.96"   # Fallback if the page sends no IP
DEFAULT_PRINTER_PORT = 9100             # Zebra raw-ZPL listener port (standard, don't change)
SERVER_PORT           = 8765            # Local bridge port (must match "Bridge port" in the page)
HTML_FILE             = "location_label_printer.html"   # Must sit next to this script
# ==========================================================================


class ZebraHandler(http.server.SimpleHTTPRequestHandler):
    """Serves the HTML page and forwards ZPL POSTed from the browser to whichever Zebra was requested."""

    def log_message(self, fmt, *args):
        # Quieter console -- only print our own status lines
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path == "/ping":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.end_headers()
            self.wfile.write(json.dumps({
                "status": "ok",
                "default_printer": f"{DEFAULT_PRINTER_IP}:{DEFAULT_PRINTER_PORT}"
            }).encode())
            return
        # Everything else (the HTML page, any assets) -- default file serving
        super().do_GET()

    def do_POST(self):
        if self.path != "/print":
            self.send_response(404)
            self._cors()
            self.end_headers()
            return

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8", errors="replace")

        try:
            data = json.loads(body)
            zpl = data.get("zpl", "")
            if not zpl:
                raise ValueError("No ZPL provided")

            ip = (data.get("printer_ip") or DEFAULT_PRINTER_IP).strip()
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                raise ValueError(f"'{ip}' doesn't look like a valid IP address")

            try:
                port = int(data.get("printer_port") or DEFAULT_PRINTER_PORT)
            except (TypeError, ValueError):
                port = DEFAULT_PRINTER_PORT

            ok, err = send_to_zebra(zpl, ip, port)

            self.send_response(200 if ok else 500)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.end_headers()
            self.wfile.write(json.dumps({
                "success": ok,
                "error": None if ok else err,
                "printer": f"{ip}:{port}",
                "bytes_sent": len(zpl.encode("utf-8"))
            }).encode())

        except Exception as e:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self._cors()
            self.end_headers()
            self.wfile.write(json.dumps({"success": False, "error": str(e)}).encode())


def send_to_zebra(zpl: str, ip: str, port: int):
    """Open a raw TCP socket to the given Zebra and push the ZPL straight through."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(10)
            s.connect((ip, port))
            s.sendall(zpl.encode("utf-8"))
        print(f"\u2713 Sent {len(zpl)} bytes to {ip}:{port}")
        return True, None
    except socket.timeout:
        msg = f"Timed out connecting to {ip}:{port} -- check the printer is on and on the network."
        print("\u2717 " + msg)
        return False, msg
    except ConnectionRefusedError:
        msg = f"Connection refused by {ip}:{port} -- check the IP address and that port {port} is open."
        print("\u2717 " + msg)
        return False, msg
    except OSError as e:
        msg = f"Network error reaching {ip}:{port}: {e}"
        print("\u2717 " + msg)
        return False, msg


def main():
    folder = os.path.dirname(os.path.abspath(__file__))
    os.chdir(folder)

    if not os.path.exists(HTML_FILE):
        print(f"WARNING: {HTML_FILE} not found in {folder}")
        print("  Put location_label_printer.html in the same folder as this script,")
        print("  or open it separately and just set 'Bridge port' to", SERVER_PORT)
        print()

    try:
        httpd = socketserver.TCPServer(("", SERVER_PORT), ZebraHandler)
    except OSError as e:
        print(f"Couldn't start on port {SERVER_PORT}: {e}")
        print("Something else may already be using that port, or the bridge is already running.")
        input("Press Enter to exit...")
        sys.exit(1)

    print("=" * 62)
    print(" ZEBRA BRIDGE RUNNING")
    print("=" * 62)
    print(f" Label page     : http://localhost:{SERVER_PORT}/{HTML_FILE}")
    print(f" Default printer: {DEFAULT_PRINTER_IP}:{DEFAULT_PRINTER_PORT}  (page can override per-print)")
    print(f" Bridge port    : {SERVER_PORT}  (must match the page's 'Bridge port' field)")
    print(" Leave this window open while you print. Ctrl+C to stop.")
    print("=" * 62)

    if os.path.exists(HTML_FILE):
        url = f"http://localhost:{SERVER_PORT}/{HTML_FILE}"
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        httpd.server_close()


if __name__ == "__main__":
    main()

