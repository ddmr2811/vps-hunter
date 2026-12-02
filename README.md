# VPS Hunter
\nCazador de servidores agotados en Hetzner Cloud.

¿Los CX y los CAX salen «not available» en la consola de Hetzner? La consola solo revisa la disponibilidad cada unos 15 minutos. La API, en cambio, intenta crear el servidor en el momento. Este script lo intenta una vez por minuto en varias ubicaciones y se para en cuanto lo consigue. Nunca crea dos.

Es un único archivo de Python 3 sin dependencias.

## Puesta en marcha (Linux con systemd)

1. En la consola de Hetzner: crea un token de lectura y escritura en tu proyecto (Security → API tokens) y sube tu clave SSH pública.
2. Copia los archivos:

```sh
mkdir -p ~/cazador-hetzner ~/.config/systemd/user
cp cazador.py ~/cazador-hetzner/
cp cazador-hetzner.service cazador-hetzner.timer ~/.config/systemd/user/
```

3. Crea `~/.config/cazador-hetzner.env` con permisos 600:

```sh
HCLOUD_TOKEN=tu_token
SSH_KEY=nombre-de-tu-clave-en-hetzner
SERVER_TYPE=cx33
LOCATIONS=fsn1,nbg1,hel1
# opcional, para que te avise al móvil:
# NOTIFY_URL=https://ntfy.sh/un-tema-dificil-de-adivinar
```

4. Prueba sin crear nada y, si todo está bien, enciéndelo:

```sh
set -a; . ~/.config/cazador-hetzner.env; set +a
python3 ~/cazador-hetzner/cazador.py --simular
systemctl --user daemon-reload
systemctl --user enable --now cazador-hetzner.timer
journalctl --user -u cazador-hetzner -f   # para ver cómo va
```

5. Cuando avise «CONSEGUIDO», apaga el temporizador: `systemctl --user disable --now cazador-hetzner.timer`.

Sin systemd vale cron: `* * * * * . ~/.config/cazador-hetzner.env && python3 ~/cazador-hetzner/cazador.py`.

## Ojo

- Cuando lo consigue, el servidor se cobra desde ese momento.
- Si Hetzner responde con un error que no sea falta de existencias, se para para no insistir a ciegas. Para reanudarlo, borra `~/.local/state/cazador-hetzner/parado.txt`.
- El token solo se lee del entorno; no lo subas a ningún repo.

Licencia MIT.
