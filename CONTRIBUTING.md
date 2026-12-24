# Contribuer

Aucun Launchpad n'est nécessaire : les tests en utilisent un faux.

## Lancer les tests

Il faut Python 3.13 ou plus récent, Mosquitto et alsa-lib. Sur Debian ou Ubuntu :

```bash
sudo apt install mosquitto libasound2t64 python3-venv
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/pytest -n 4
```

Pour les tests des visuels, il faut aussi Node 20 ou plus récent :

```bash
npm ci --prefix launchpad_x_visuels --ignore-scripts
```

Chaque test MQTT démarre son propre Mosquitto sur un port libre. Sans Mosquitto, sans
alsa-lib ou sans Node, les tests concernés sont ignorés sur votre machine, mais pas sur GitHub.

## Essayer sans Launchpad

Cette commande lance le pont avec le faux Launchpad, dessiné dans le terminal. Home
Assistant y voit un vrai appareil, s'il utilise le même broker :

```bash
MQTT_HOST=localhost .venv/bin/python tests/run_fake.py
```

## Construire l'image

```bash
docker build -t launchpad-x launchpad_x
```

```bash
docker build -t launchpad-x-visuels launchpad_x_visuels
```

## Organisation du code

Le pont est dans `launchpad_x/launchpad_bridge` :

| Fichier | Rôle |
|---|---|
| `coords.py` | Coordonnées et index MIDI |
| `protocol.py` | Messages envoyés au Launchpad et reçus de lui |
| `surface.py` | Ce qui doit être affiché, et ce qui l'est déjà |
| `midi.py` | Interface avec le matériel, réalisée par `alsa.py` et par le faux Launchpad |
| `link.py` | Ouverture du port, lecture, écriture, reconnexion |
| `bridge.py`, `discovery.py` | MQTT et découverte par Home Assistant |
| `config.py`, `app.py` | Réglages, démarrage et arrêt |

Les visuels sont dans `launchpad_x_visuels` : `visuels.mjs` les dessine, `app.mjs` les
envoie au pont par MQTT.

## Proposer une modification

- Une pull request par sujet, avec un test quand le comportement change.
- Pas de visuels ni de logique de décoration dans `launchpad_x` : cette app reste un
  simple pont. Les visuels vont dans `launchpad_x_visuels`.
- Le texte d'un déclencheur (« Pad x0 y1 »), les topics et les `unique_id` ne doivent pas
  changer : des automatisations en dépendent.
- Dites si vous avez essayé avec un vrai Launchpad X.
- N'incluez ni mot de passe, ni adresse de votre réseau, y compris dans les journaux.
