"""Losslessly optimize static image copies for the WeChat export."""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import shutil
import subprocess

from PIL import Image

TRIGGER_BYTES = 5_000_000
TARGET_BYTES = 4_800_000


def optimize_image(data):
    """Return an export payload and a receipt for images over 5 MB."""
    if len(data) <= TRIGGER_BYTES:
        return data, None

    result = {'original_bytes': len(data), 'export_bytes': len(data),
              'status': 'kept_original', 'reason': 'target_unreachable_losslessly'}
    try:
        with Image.open(BytesIO(data)) as original:
            if getattr(original, 'is_animated', False):
                result['reason'] = 'animated_image'
                return data, result
            if original.format == 'JPEG':
                jpegtran = shutil.which('jpegtran')
                if jpegtran is None:
                    result['reason'] = 'jpegtran_unavailable'
                    return data, result
                candidate = subprocess.run(
                    [jpegtran, '-copy', 'all', '-optimize', '-progressive'],
                    input=data, capture_output=True, check=True,
                ).stdout
            elif original.format in ('PNG', 'WEBP'):
                buffer = BytesIO()
                options = {key: original.info[key] for key in ('icc_profile', 'exif', 'transparency', 'dpi')
                           if key in original.info}
                if original.format == 'WEBP':
                    options.update(lossless=True, exact=True, method=6)
                else:
                    options['optimize'] = True
                original.save(buffer, original.format, **options)
                candidate = buffer.getvalue()
            else:
                result['reason'] = 'unsupported_lossless_format'
                return data, result

            if len(candidate) > TARGET_BYTES:
                return data, result
            with Image.open(BytesIO(candidate)) as optimized:
                same_metadata = all(original.info.get(key) == optimized.info.get(key)
                                    for key in ('icc_profile', 'gamma', 'srgb', 'chromaticity', 'transparency'))
                if (optimized.size != original.size or optimized.format != original.format
                        or original.getexif().get(274) != optimized.getexif().get(274)
                        or not same_metadata
                        or optimized.mode != original.mode
                        or optimized.tobytes() != original.tobytes()
                        or (original.mode == 'P' and
                            optimized.convert('RGBA').tobytes() != original.convert('RGBA').tobytes())):
                    result['reason'] = 'image_verification_failed'
                    return data, result
    except (OSError, ValueError, subprocess.CalledProcessError):
        result['reason'] = 'lossless_optimization_failed'
        return data, result

    return candidate, {'original_bytes': len(data), 'export_bytes': len(candidate),
                       'status': 'optimized', 'original_sha256': hashlib.sha256(data).hexdigest(),
                       'export_sha256': hashlib.sha256(candidate).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path, help='新建压缩副本，保留原始文件')
    args = parser.parse_args()
    payload, receipt = optimize_image(args.source.read_bytes())
    if receipt and receipt['status'] == 'optimized':
        with args.destination.open('xb') as output:
            output.write(payload)
    print(json.dumps(receipt, ensure_ascii=False))
