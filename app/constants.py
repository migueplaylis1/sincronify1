GENRES = [
    "Afro",
    "Bachata",
    "Corridos",
    "Cristianas",
    "Cumbia",
    "Latino",
    "Mariachi",
    "Merengue",
    "Pop",
    "Rap",
    "Reggae",
    "Reggaeton",
]

SPOTIFY_SCOPES = " ".join(
    [
        "playlist-read-private",
        "playlist-read-collaborative",
        "playlist-modify-public",
        "playlist-modify-private",
        "user-read-private",
    ]
)

TASK_ACTIONS = ("add", "move", "remove")
TASK_STATUSES = ("pending", "running", "done", "error")
LOG_LEVELS = ("INFO", "WARNING", "ERROR")
