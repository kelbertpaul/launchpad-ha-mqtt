"""Coordonnées du Launchpad X.

x va de 0 à 8 de gauche à droite, y de 0 à 8 de haut en bas. La rangée y = 0 et
la colonne x = 8 sont les boutons, (8, 0) est le logo : il s'allume, mais ce
n'est pas un bouton. Le reste est la grille de 64 pads.

Une « position » est le rang d'une LED dans une image, rangée par rangée depuis
le haut à gauche : position = y * 9 + x.
"""

SIZE = 9
LED_COUNT = SIZE * SIZE
LOGO = (8, 0)

# Toutes les coordonnées, dans l'ordre d'une image.
ALL_LEDS = [(x, y) for y in range(SIZE) for x in range(SIZE)]
# Tout ce sur quoi on peut appuyer.
ALL_INPUTS = [xy for xy in ALL_LEDS if xy != LOGO]
# Les quatre coins de la grille de pads, sans les boutons.
GRID_CORNERS = [(0, 1), (7, 1), (0, 8), (7, 8)]
# Orientations possibles : degrés, dans le sens des aiguilles d'une montre.
ROTATIONS = (0, 90, 180, 270)


def is_valid(x: int, y: int) -> bool:
    return 0 <= x < SIZE and 0 <= y < SIZE


def is_pad(x: int, y: int) -> bool:
    return 0 <= x <= 7 and 1 <= y <= 8


def to_midi(x: int, y: int) -> int:
    """Index MIDI d'une LED : 91 en haut à gauche, 11 en bas à gauche."""
    if not is_valid(x, y):
        raise ValueError(f"coordonnées hors du Launchpad : x={x} y={y}")
    return (9 - y) * 10 + x + 1


def from_midi(index: int) -> tuple[int, int] | None:
    """Coordonnées d'un index MIDI, ou None s'il ne correspond à rien."""
    row, column = divmod(index, 10)
    if not (1 <= row <= 9 and 1 <= column <= 9):
        return None
    return column - 1, 9 - row


def to_device(x: int, y: int, rotation: int) -> tuple[int, int]:
    """Coordonnées gravées de la touche vue en (x, y) quand le Launchpad est tourné.

    La grille de pads tourne sur elle-même : (0, 1) est toujours le pad en haut à
    gauche pour l'utilisateur. Des boutons, la rangée horizontale garde y = 0 et la
    colonne verticale x = 8, de quelque côté qu'elles se retrouvent, et chaque
    bouton garde le numéro de la colonne ou de la rangée de pads qu'il touche.
    """
    for _ in range(rotation // 90):
        x, y = (y - 1 if y > 0 else 8), (8 - x if x < 8 else 0)
    return x, y


def to_position(x: int, y: int) -> int:
    if not is_valid(x, y):
        raise ValueError(f"coordonnées hors du Launchpad : x={x} y={y}")
    return y * SIZE + x


def label(x: int, y: int) -> str:
    """Nom affiché dans Home Assistant.

    Les automatisations enregistrent ce texte pour retrouver leur déclencheur :
    le modifier casserait celles qui existent.
    """
    if (x, y) == LOGO:
        return "Logo"
    return f"{'Pad' if is_pad(x, y) else 'Bouton'} x{x} y{y}"
