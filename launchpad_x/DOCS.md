# Launchpad X

## Premier démarrage

1. Installez et démarrez l'app **Mosquitto broker**, et configurez l'intégration **MQTT**.
2. Branchez le Launchpad X en USB, puis démarrez cette app.
3. Ouvrez le journal. Il indique le port trouvé, par exemple
   `Launchpad X trouvé sur hw:1,0,1`, et les quatre coins de la grille s'allument un
   instant : rouge et vert en haut, bleu et jaune en bas.
4. Appuyez sur des pads : chaque appui s'écrit dans le journal.

Un appareil **Launchpad X** apparaît dans l'intégration MQTT.

## Coordonnées

`x` va de 0 à 8 de gauche à droite, `y` de 0 à 8 de haut en bas.

| Zone | Coordonnées |
|---|---|
| Boutons du haut | `y` = 0, `x` de 0 à 7 |
| Logo (s'allume, mais n'est pas un bouton) | `x` = 8, `y` = 0 |
| Boutons de droite | `x` = 8, `y` de 1 à 8 |
| Grille de 64 pads | `x` de 0 à 7, `y` de 1 à 8 |

Le pad en haut à gauche de la grille est donc `x` = 0, `y` = 1.

### Launchpad tourné

Le réglage **Orientation** indique où se trouve le logo, vu de votre place :

| Orientation | Logo | Boutons `y` = 0 | Boutons `x` = 8 |
|---|---|---|---|
| 0 | en haut à droite | en haut | à droite |
| 90 | en bas à droite | en bas | à droite |
| 180 | en bas à gauche | en bas | à gauche |
| 270 | en haut à gauche | en haut | à gauche |

Le pad en haut à gauche, vu de votre place, reste `x` = 0, `y` = 1. Au démarrage, les coins
rouge et vert doivent donc s'allumer en haut. Chaque bouton garde le numéro de la colonne
ou de la rangée de pads qu'il touche. Le texte défilant ne tourne pas : c'est le Launchpad
qui le dessine.

## Dans Home Assistant

- **Déclencheurs d'appareil** : un par pad et par bouton, pour l'appui. Dans l'éditeur
  d'automatisations, choisissez **Appareil**, puis **Launchpad X**, puis par exemple
  « Pad x0 y1 ».
- **Appui** (`event`) : tous les appuis (`press`) et relâchements (`release`), avec `x`,
  `y` et `velocity` en attributs.
- **Launchpad X** (`light`) : toutes les LED ensemble.
  - Choisir une couleur la donne à toutes les LED, à la place des leurs.
  - Éteindre garde les couleurs, et les pads restent utilisables. Les couleurs reçues
    pendant l'arrêt s'affichent au rallumage.
  - Allumer fait revenir les couleurs. S'il n'y en a aucune, tout s'allume dans la
    dernière couleur choisie ici, blanc au départ.
  - La luminosité est générale : elle se combine avec celle de chaque LED.
- **LED x… y…** (`light`) : une lumière par LED. Elles sont désactivées au départ :
  ouvrez la page de l'appareil, puis l'entité voulue, pour activer celles qui vous
  servent.
- **Branché** (`binary_sensor`) : indique si le Launchpad est là.

Les lumières restent disponibles quand le Launchpad est débranché. Les couleurs reçues
pendant ce temps s'affichent à son retour. Les couleurs sont aussi conservées quand
l'app redémarre.

Quand l'app s'arrête, le Launchpad s'éteint, reprend sa luminosité et son aftertouch
d'origine, puis revient à son usage normal.

## Deux automatisations à copier

Remplacez `light.bureau` par votre lampe. Pour coller un exemple, créez une
automatisation, puis choisissez **⋮ > Modifier en YAML**.

### Un pad bascule une lampe

```yaml
alias: Pad - bascule la lampe du bureau
triggers:
  - trigger: mqtt
    topic: launchpad_x/input/0_1
    payload: press
actions:
  - action: light.toggle
    target:
      entity_id: light.bureau
```

Depuis l'interface, le déclencheur d'appareil « Pad x0 y1 » fait la même chose.

### La couleur du pad suit la lampe

Vert quand la lampe est allumée, rouge faible quand elle est éteinte :

```yaml
alias: Pad - couleur selon la lampe du bureau
triggers:
  - trigger: state
    entity_id: light.bureau
    to:
  # Au démarrage de Home Assistant ou de l'app, la lampe a pu changer entre-temps.
  - trigger: mqtt
    topic: launchpad_x/status
    payload: online
actions:
  - action: mqtt.publish
    data:
      topic: launchpad_x/led/set
      payload: >-
        {{ {"x": 0, "y": 1, "color": [0, 255, 0] if is_state("light.bureau", "on") else [40, 0, 0]} | to_json }}
mode: queued
```

Pour tout faire depuis l'interface, activez l'entité **LED x0 y1** et utilisez les
actions habituelles des lumières.

## Commandes MQTT

`launchpad_x` est le préfixe par défaut. Les couleurs sont `[rouge, vert, bleu]`, de 0 à
255. Pour une LED donnée, la dernière commande reçue l'emporte, d'où qu'elle vienne.
Publiez sans `retain` : une commande retenue est ignorée si elle est rejouée à la
connexion.

| Topic | Contenu |
|---|---|
| `launchpad_x/led/set` | Une LED ou une liste : `[{"x":0,"y":1,"color":[255,0,0]}]` |
| `launchpad_x/frame/set` | Les 81 couleurs, rangée par rangée depuis le haut à gauche : `[[255,0,0],[0,0,0],…]` |
| `launchpad_x/clear` | Éteint toutes les LED et arrête le texte. Contenu libre |
| `launchpad_x/text/set` | `{"text":"Bonjour","color":[255,255,255],"speed":7,"loop":false}` |

**Images.** `frame/set` accepte 25 images par seconde. Si le Launchpad ne suit pas, les
images intermédiaires sont sautées et la plus récente s'affiche. L'état des lumières
dans Home Assistant est mis à jour une fois par seconde environ.

**Texte.** Seul `text` est obligatoire ; un texte simple, sans JSON, convient aussi. Un
texte vide arrête le défilement. `speed` est en pads par seconde, de 1 à 63, ou de -1 à
-64 pour défiler dans l'autre sens. Les accents sont retirés, car le Launchpad ne les
affiche pas. Le texte passe sur les pads et les boutons de droite ; les couleurs qu'il
recouvre reviennent ensuite. Un texte reçu quand le Launchpad est éteint ou débranché
n'est pas affiché, sauf s'il est en boucle : il apparaît alors au retour.

### Topics publiés

| Topic | Contenu |
|---|---|
| `launchpad_x/event` | `{"event_type":"press","x":0,"y":1,"velocity":87}` |
| `launchpad_x/input/<x>_<y>` | `press` ou `release` |
| `launchpad_x/status` | `online` ou `offline` : état de l'app |
| `launchpad_x/connected` | `ON` ou `OFF` : Launchpad branché |
| `launchpad_x/pressure` | `{"x":0,"y":1,"value":50}`, avec l'aftertouch seulement |

## Réglages

- **rotation** : orientation du Launchpad, 0, 90, 180 ou 270.
- **topic_prefix** : premier élément des topics, `launchpad_x` par défaut. À changer si
  deux Launchpad utilisent le même broker.
- **discovery_prefix** : préfixe de découverte de l'intégration MQTT, `homeassistant`
  par défaut.
- **aftertouch** : publie la pression sur les pads enfoncés. Désactivé par défaut.
- **log_level** : `debug` ajoute les relâchements et les messages MIDI inconnus.
- **midi_port** : à laisser vide. Sinon, une adresse ALSA comme `hw:1,0,1`.

## En cas de problème

- **« Launchpad X introuvable »** : essayez un autre câble, car certains ne font que
  charger, et un autre port USB. Vérifiez que le Launchpad apparaît dans **Paramètres >
  Système > Matériel**.
- **« Vu par le système, mais inaccessible »** : redémarrez l'app en laissant le
  Launchpad branché. Si le message revient, ouvrez un ticket avec le journal.
- **« Un autre programme utilise ce port »** : arrêtez l'autre app qui utilise le MIDI.
- **L'appareil n'apparaît pas dans Home Assistant** : vérifiez que le journal contient
  « Connecté au broker MQTT » et que l'intégration MQTT est configurée.
- **La vélocité vaut toujours 127** : le Launchpad est réglé sur une vélocité fixe. Arrêtez
  l'app, maintenez **Session** une demi-seconde pour ouvrir ses réglages, et changez la
  courbe de vélocité. Les boutons, eux, envoient toujours 127.
- **Une couleur ne change pas** : une commande refusée est expliquée dans le journal.
