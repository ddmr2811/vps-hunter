#!/usr/bin/env python3
"""Cazador de servidores agotados en Hetzner Cloud.

La consola de Hetzner solo revisa la disponibilidad cada unos 15 minutos. La API
intenta crear el servidor en el momento, así que pilla los huecos que dejan las
cancelaciones. Lánzalo una vez por minuto (con el temporizador de systemd que lo
acompaña o con cron). En cada pasada prueba las ubicaciones por orden. Si no hay
existencias, sigue esperando. Con cualquier otro error se para. Cuando consigue
el servidor, avisa y no vuelve a crear otro.

Configuración por variables de entorno:
  HCLOUD_TOKEN   token de lectura y escritura del proyecto (obligatorio)
  SSH_KEY        nombre de una clave SSH ya subida al proyecto (obligatorio)
  SERVER_NAME    nombre del servidor (por defecto: cazado-1)
  SERVER_TYPE    tipo (por defecto: cx33)
  IMAGE          imagen (por defecto: ubuntu-24.04)
  LOCATIONS      ubicaciones por orden (por defecto: fsn1,nbg1,hel1)
  NOTIFY_URL     opcional; recibe un POST con el aviso (por ejemplo https://ntfy.sh/<tu-tema>)

Uso:  python3 cazador.py             una pasada real (se cobra si lo consigue)
      python3 cazador.py --simular   comprueba todo y enseña la petición sin crear nada
Sin dependencias: solo la biblioteca estándar de Python 3.
"""
import fcntl
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.hetzner.cloud/v1"
DIR = os.path.expanduser("~/.local/state/cazador-hetzner")
HECHO = os.path.join(DIR, "conseguido.json")
PARADO = os.path.join(DIR, "parado.txt")

NOMBRE = os.environ.get("SERVER_NAME", "cazado-1")
TIPO = os.environ.get("SERVER_TYPE", "cx33")
IMAGEN = os.environ.get("IMAGE", "ubuntu-24.04")
UBICACIONES = os.environ.get("LOCATIONS", "fsn1,nbg1,hel1").split(",")
CLAVE_SSH = os.environ.get("SSH_KEY", "")
AVISO = os.environ.get("NOTIFY_URL", "")
TOKEN = os.environ.get("HCLOUD_TOKEN", "")

# Errores que solo significan «ahora no hay sitio» o «inténtalo luego».
SIN_SITIO = {"resource_unavailable", "placement_error"}
PASAJERO = {"rate_limit_exceeded", "conflict", "locked", "service_error"}


def api(metodo, ruta, cuerpo=None):
    """Devuelve (código HTTP, json). Un error HTTP no lanza excepción."""
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(API + ruta, data=datos, method=metodo, headers={
        "Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def codigo_error(cod, d):
    return (d.get("error") or {}).get("code", "http_%s" % cod)


def apunta(texto):
    print(time.strftime("%Y-%m-%d %H:%M:%S ") + texto, flush=True)


def avisa(texto):
    apunta(texto)
    if AVISO:
        try:
            urllib.request.urlopen(urllib.request.Request(AVISO, data=texto.encode()), timeout=15)
        except Exception as e:  # un aviso que falla no debe tumbar al cazador
            apunta("aviso no enviado: %s" % type(e).__name__)


def para(motivo):
    with open(PARADO, "w") as f:
        f.write(motivo + "\n")
    avisa("Cazador PARADO: " + motivo + ". Bórralo de %s para reanudar." % PARADO)
    return 1


def busca(ruta, clave, nombre):
    cod, d = api("GET", "%s?name=%s" % (ruta, nombre))
    if cod != 200:
        raise RuntimeError("%s: %s" % (ruta, codigo_error(cod, d)))
    return d[clave][0] if d[clave] else None


def main():
    simular = "--simular" in sys.argv
    if not TOKEN or not CLAVE_SSH:
        print("Faltan HCLOUD_TOKEN o SSH_KEY.")
        return 1
    os.makedirs(DIR, exist_ok=True)
    cerrojo = open(os.path.join(DIR, "cazador.lock"), "w")
    try:  # si la pasada anterior sigue en marcha, esta no hace nada
        fcntl.flock(cerrojo, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0
    if os.path.exists(HECHO):
        print("Ya conseguido: " + open(HECHO).read().strip())
        return 0
    if os.path.exists(PARADO) and not simular:
        print("Parado: " + open(PARADO).read().strip())
        return 0

    try:
        existente = busca("/servers", "servers", NOMBRE)
        clave = busca("/ssh_keys", "ssh_keys", CLAVE_SSH)
    except RuntimeError as e:
        return 1 if simular else para("comprobación previa: %s" % e)
    if existente:  # nunca crea dos
        with open(HECHO, "w") as f:
            json.dump({"id": existente["id"], "nota": "ya existía"}, f)
        apunta("%s ya existe: no se crea otro" % NOMBRE)
        return 0
    if not clave:
        return 1 if simular else para("no hay ninguna clave SSH llamada %s en el proyecto" % CLAVE_SSH)

    for lugar in UBICACIONES:
        cuerpo = {"name": NOMBRE, "server_type": TIPO, "image": IMAGEN, "location": lugar,
                  "ssh_keys": [clave["id"]], "start_after_create": True}
        if simular:
            print("SIMULACIÓN, no se envía: POST /servers " + json.dumps(cuerpo))
            continue
        cod, d = api("POST", "/servers", cuerpo)
        if cod in (200, 201) and "server" in d:
            s = d["server"]
            ip = (s["public_net"]["ipv4"] or {}).get("ip")
            with open(HECHO, "w") as f:
                json.dump({"id": s["id"], "ip": ip, "ubicacion": lugar}, f)
            avisa("CONSEGUIDO %s en %s: %s, IP %s. Ya se está cobrando." % (TIPO, lugar, NOMBRE, ip))
            return 0
        codigo = codigo_error(cod, d)
        if codigo in SIN_SITIO:
            apunta("%s: sin existencias" % lugar)
        elif codigo in PASAJERO or cod >= 500:
            apunta("%s: fallo pasajero (%s), se reintenta en la próxima pasada" % (lugar, codigo))
        else:
            return para("%s respondió %s" % (lugar, codigo))
    return 0


if __name__ == "__main__":
    sys.exit(main())
