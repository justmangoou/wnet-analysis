"""PlatformIO pre-build script: turn .env into -D compiler macros.

Precedence (high to low): real environment variables, .env, .env.example.
If HOST_IP is empty the build machine's LAN IP is auto-detected.
The Wi-Fi password is injected but never printed.
"""
import os
import socket

try:  # Only available inside PlatformIO/SCons; keeps the helpers importable.
    Import("env")  # noqa: F821
except NameError:
    env = None

STRING_KEYS = ["WIFI_SSID", "WIFI_PASSWORD", "HOST_IP", "MQTT_TOPIC"]
INT_KEYS = [
    "HTTP_PORT", "MQTT_PORT", "COAP_PORT", "BENCH_CYCLES", "BENCH_BURST",
    "BENCH_GAP_MS", "BENCH_CYCLE_GAP_MS", "DEMO_INTERVAL_MS",
]


def parse_env_file(path):
    """Parse simple KEY=VALUE lines; quotes optional, '#' starts a comment."""
    values = {}
    if not os.path.isfile(path):
        return values
    with open(path, encoding="utf-8") as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, rest = line.partition("=")
            rest = rest.strip()
            if rest[:1] in ('"', "'"):
                end = rest.find(rest[0], 1)
                value = rest[1:end] if end != -1 else rest[1:]
            else:
                value = rest.split(" #", 1)[0].strip()
            values[key.strip()] = value
    return values


def detect_lan_ip():
    """IP of the interface used for the default route (no packet is sent)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("10.255.255.255", 1))
        return sock.getsockname()[0]
    except OSError:
        return ""
    finally:
        sock.close()


def load_config(root):
    cfg = parse_env_file(os.path.join(root, ".env.example"))
    cfg.update(parse_env_file(os.path.join(root, ".env")))
    for key in STRING_KEYS + INT_KEYS:
        if key in os.environ:
            cfg[key] = os.environ[key]
    if not cfg.get("HOST_IP"):
        cfg["HOST_IP"] = detect_lan_ip()
    return cfg


def validate(cfg):
    if not cfg.get("WIFI_SSID"):
        raise SystemExit("[pio_env] WIFI_SSID is empty: set it in .env (see .env.example)")
    if not cfg.get("HOST_IP"):
        raise SystemExit("[pio_env] could not detect a LAN IP: set HOST_IP in .env")
    for key in INT_KEYS:
        try:
            int(cfg[key])
        except (KeyError, ValueError):
            raise SystemExit("[pio_env] %s must be an integer, got %r" % (key, cfg.get(key)))


def apply(build_env):
    cfg = load_config(os.path.dirname(build_env.subst("$PROJECT_DIR")))  # .env is at the repo root
    validate(cfg)
    defines = [(k, build_env.StringifyMacro(cfg.get(k, ""))) for k in STRING_KEYS]
    defines += [(k, int(cfg[k])) for k in INT_KEYS]
    build_env.Append(CPPDEFINES=defines)
    print("[pio_env] host=%s ssid=%s (%s)" % (
        cfg["HOST_IP"], cfg["WIFI_SSID"],
        "password set" if cfg.get("WIFI_PASSWORD") else "open"))


if env is not None:
    apply(env)  # noqa: F821
