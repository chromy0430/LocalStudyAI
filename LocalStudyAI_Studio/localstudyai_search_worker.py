"""Initialize native ML libraries outside the Windows MCP stdio event-loop threads."""
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(os.environ.get('LOCALSTUDY_APP_DIR', Path(__file__).resolve().parent))))


def search(payload):
    import numpy as np
    from sentence_transformers import SentenceTransformer
    from studio_core.search import load_combined, search_index
    model = SentenceTransformer('google/embeddinggemma-2',device='cpu',
                                config_kwargs={'vision_config':None,'audio_config':None})
    vector = np.asarray(model.encode(payload['question'],prompt_name='SearchQuery',normalize_embeddings=True),dtype=np.float32)
    index = load_combined()
    hits = search_index(index,vector,set(payload['kinds']),k=payload['count'])
    return [{key:value for key,value in hit.items() if key not in ('embedding','vector')} for hit in hits]


if __name__ == '__main__':
    payload = json.loads(sys.stdin.read())
    with redirect_stdout(sys.stderr):
        result = search(payload)
    print(json.dumps(result,ensure_ascii=False))
