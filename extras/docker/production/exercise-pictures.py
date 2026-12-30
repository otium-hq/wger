"""
Fetches wger.de's exercise images into a folder, for servers that don't download any themselves.

exercise-pictures.py FOLDER writes one webp per image, 800 pixels at most, and images.json with
what the API says about each. An image that names no author is left out: its license asks for one.
"""

# Standard Library
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from urllib.request import (
    Request,
    urlopen,
)

# Third Party
from PIL import (
    Image,
    ImageOps,
)


LIST = 'https://wger.de/api/v2/exerciseimage/?limit=100'
SIZE = (800, 800)


def fetch(url: str) -> bytes:
    with urlopen(Request(url, headers={'User-Agent': 'wger-image-build'}), timeout=60) as reply:
        return reply.read()


def save(folder: Path, data: dict) -> dict:
    name = f'{data["uuid"]}.webp'
    with Image.open(BytesIO(fetch(data['image']))) as image:
        small = ImageOps.exif_transpose(image).convert('RGBA')
        small.thumbnail(SIZE)
        small.save(folder / name, quality=80)
    return data | {'image': name}


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    images, url = [], LIST
    while url:
        page = json.loads(fetch(url))
        images += [data for data in page['results'] if data['license_author'].strip()]
        url = page['next']
    with ThreadPoolExecutor(4) as pool:
        images = list(pool.map(lambda data: save(folder, data), images))
    (folder / 'images.json').write_text(json.dumps(images))
    print(f'{len(images)} images')


main(Path(sys.argv[1]))
