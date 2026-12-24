# Launchpad X Visuels

Cette app joue des visuels sur le Launchpad X. Elle passe par l'app **Launchpad X**, qui
doit être installée et démarrée.

## Choisir un visuel

Après le démarrage, une liste **Visuel** apparaît sur la page de l'appareil
**Launchpad X**, dans l'intégration MQTT. **Aucun** arrête le visuel et éteint la grille.

- **Luminosité, marche et arrêt** : ce sont ceux de la lumière **Launchpad X**. Éteindre
  masque le visuel sans l'arrêter. Choisir un visuel rallume le Launchpad.
- **Éclat des visuels** : rend les couleurs plus vives, 60 % au départ. À 0, ce sont celles
  d'origine. Les fonds presque noirs ne changent pas, pour garder le contraste.
- **Choisir une couleur** sur cette lumière arrête le visuel et le remplace.
- **Au redémarrage**, le dernier visuel choisi reprend.

Pendant qu'un visuel joue, il recouvre les couleurs que vos automatisations donnent aux
pads. Les appuis continuent de déclencher vos automatisations.

## Les visuels

| Famille | Visuels |
|---|---|
| Horloges | Heure et jauge, Heure défilante, Heure complète, En alternance |
| Ambiances | Feu de cheminée, Aurore boréale, Lampe à lave, Océan, Coucher de soleil, Nuit étoilée, Aplats de couleurs, Arc-en-ciel |
| Pixel art | Cœur, Envahisseur, Chat, Sapin de Noël |
| Exemples | Météo, Maison, Fantôme |

Les horloges suivent le fuseau horaire de Home Assistant.

**Météo**, **Maison** et **Fantôme** sont des démonstrations : ils montrent des données
inventées, pas celles de votre maison.

## Automatisations à copier

Dans l'éditeur, créez une automatisation, puis choisissez **⋮ > Modifier en YAML**.
Vérifiez le nom de l'entité sur la page de l'appareil.

### Un bouton passe au visuel suivant

```yaml
alias: Launchpad - visuel suivant
triggers:
  - trigger: mqtt
    topic: launchpad_x/input/0_0
    payload: press
actions:
  - action: select.select_next
    target:
      entity_id: select.launchpad_x_visuel
```

### Un feu de cheminée le soir

```yaml
alias: Launchpad - feu de cheminée le soir
triggers:
  - trigger: sun
    event: sunset
actions:
  - action: select.select_option
    target:
      entity_id: select.launchpad_x_visuel
    data:
      option: Feu de cheminée
```

## Topics MQTT

| Topic | Contenu |
|---|---|
| `launchpad_x/visual/set` | Nom du visuel à jouer, ou `Aucun`. Sans `retain` |
| `launchpad_x/visual/state` | Visuel en cours |
| `launchpad_x/visual/vividness/set` | Éclat, de 0 à 100. Sans `retain` |
| `launchpad_x/visual/vividness/state` | Éclat en cours |
| `launchpad_x/visual/status` | `online` ou `offline` : état de l'app |

## Réglages

- **topic_prefix** : le même que dans l'app Launchpad X.
- **discovery_prefix** : préfixe de découverte de l'intégration MQTT, `homeassistant`
  par défaut.

## En cas de problème

- **La liste « Visuel » est indisponible** : l'app Launchpad X est-elle démarrée ?
- **Rien ne s'affiche** : l'entité **Branché** doit être sur « Connecté ».
- **Les couleurs sont ternes** : mettez la lumière **Launchpad X** à 100 %, puis augmentez
  **Éclat des visuels**.
- **Un pad ne garde pas sa couleur** : un visuel le recouvre. Choisissez **Aucun**.

## Ajouter un visuel

Les visuels sont dans `visuels.mjs`. Chacun s'écrit `[nom, description, (x, y, t) => [r, v, b]]` :
la fonction donne la couleur d'une LED, de 0 à 1, à l'instant `t` en secondes.
