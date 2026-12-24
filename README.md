# Launchpad X pour Home Assistant

Une app Home Assistant (anciennement « add-on ») qui relie un Novation Launchpad X,
branché en USB sur la machine de Home Assistant, à Home Assistant :

- un appui sur un pad ou un bouton déclenche une automatisation ;
- Home Assistant allume, colore et éteint chaque LED.

L'app ne fait que ce pont, par MQTT. Elle n'affiche aucun visuel d'elle-même : c'est le
rôle d'une deuxième app, facultative, **Launchpad X Visuels**. Elle ajoute 19 visuels
(horloges, feu de cheminée, aurore boréale, pixel art…) à choisir depuis Home Assistant.

> Projet indépendant, sans lien avec Novation ni Focusrite. « Novation » et
> « Launchpad » sont des marques de leur propriétaire.

**État du projet : expérimental.** L'app est essayée avec un vrai Launchpad X sur un
Raspberry Pi avec Home Assistant OS : détection, appuis, couleurs, débranchement et
rebranchement.

## Installation

Il faut Home Assistant OS, sur une machine `aarch64` (Raspberry Pi 64 bits) ou `amd64`.

1. Installez et démarrez l'app **Mosquitto broker**, puis acceptez l'intégration
   **MQTT** que Home Assistant propose dans **Paramètres > Appareils et services**.
2. Ajoutez ce dépôt à votre Home Assistant avec ce bouton :

   [![Ajouter ce dépôt d'apps à mon Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fkelbertpaul%2Flaunchpad-ha-mqtt)

   Ou à la main : dans **Paramètres > Applications > Installer une application**,
   ouvrez le menu **⋮ > Dépôts** et ajoutez
   `https://github.com/kelbertpaul/launchpad-ha-mqtt`.
3. Dans la liste des applications, installez **Launchpad X**. L'image est construite sur votre machine : comptez
   quelques minutes sur un Raspberry Pi.
4. Branchez le Launchpad, démarrez l'app et ouvrez son **journal**. Les quatre coins
   de la grille s'allument un instant, et chaque appui s'écrit dans le journal.

Un appareil **Launchpad X** apparaît dans l'intégration MQTT. La
[documentation](launchpad_x/DOCS.md) décrit les entités, les commandes MQTT et deux
automatisations prêtes à copier.

Pour les visuels, installez aussi **Launchpad X Visuels** et démarrez-la : une liste
**Visuel** s'ajoute au même appareil. Elle a sa propre
[documentation](launchpad_x_visuels/DOCS.md).

## Sans Home Assistant OS

Les apps n'existent que si le Supervisor est là. Si Home Assistant tourne dans un
simple conteneur Docker, lancez le pont comme un conteneur de plus. Ce qui change :

- le broker MQTT et l'intégration MQTT sont à installer vous-même ;
- les réglages passent par des variables d'environnement ;
- l'accès au port MIDI est à donner à la main ;
- les mises à jour aussi sont manuelles.

```yaml
services:
  launchpad:
    build: https://github.com/kelbertpaul/launchpad-ha-mqtt.git#main:launchpad_x
    restart: unless-stopped
    environment:
      MQTT_HOST: mosquitto
      MQTT_USERNAME: launchpad
      MQTT_PASSWORD: ${MQTT_PASSWORD}
    volumes:
      - ./launchpad:/data
      - /dev/snd:/dev/snd
    # 116 est le numéro des périphériques son de Linux. Cette règle, avec le volume
    # /dev/snd, permet de débrancher et rebrancher le Launchpad à chaud.
    device_cgroup_rules:
      - "c 116:* rmw"
```

Mettez le mot de passe dans un fichier `.env` à côté, pas dans ce fichier.

| Variable | Défaut | Rôle |
|---|---|---|
| `MQTT_HOST` | | Adresse du broker, obligatoire |
| `MQTT_PORT` | `1883`, ou `8883` avec TLS | Port du broker |
| `MQTT_USERNAME`, `MQTT_PASSWORD` | | Identifiants |
| `MQTT_TLS` | `false` | Connexion chiffrée |
| `MQTT_CA_FILE` | | Certificat d'autorité, s'il n'est pas public |
| `MQTT_TLS_INSECURE` | `false` | Ne vérifie pas le certificat |
| `ROTATION`, `TOPIC_PREFIX`, `DISCOVERY_PREFIX`, `AFTERTOUCH`, `LOG_LEVEL`, `MIDI_PORT` | | Voir les [réglages](launchpad_x/DOCS.md#réglages) |

Pour les visuels, ajoutez un deuxième conteneur. Il n'a pas besoin du port MIDI, et accepte
les mêmes variables `MQTT_*`, `TOPIC_PREFIX` et `DISCOVERY_PREFIX` :

```yaml
  launchpad-visuels:
    build: https://github.com/kelbertpaul/launchpad-ha-mqtt.git#main:launchpad_x_visuels
    restart: unless-stopped
    environment:
      TZ: Europe/Paris
      MQTT_HOST: mosquitto
      MQTT_USERNAME: launchpad
      MQTT_PASSWORD: ${MQTT_PASSWORD}
    volumes:
      - ./launchpad-visuels:/data
```

Pour le visuel **Météo**, ajoutez `HA_URL` (l'adresse de Home Assistant), `HA_TOKEN` (un jeton
d'accès longue durée, à mettre aussi dans `.env`) et, au besoin, `WEATHER_ENTITY`.

## Contribuer

Les tests se lancent sans Launchpad : voir [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[MIT](LICENSE)
