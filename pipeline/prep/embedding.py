"""뜻을 숫자로 바꾼다. **이 파일도 데이터베이스를 모른다.**

    들어오는 것   ["[비타민C 필링 로션 > 주의사항] 고농도...", ...]   ― 그냥 글 목록
    나가는 것     [[0.018827, -0.024955, ...], ...]                 ― 그냥 숫자 목록

임베딩기를 만드는 자리가 이 파일 하나뿐이다. 부르는 쪽(03_embed.py)은 모델이
무엇인지 모른다. 6일차에 상용 API 로 갈아끼울 때 고치는 곳이 여기 한 군데다.

숫자를 어떻게 **저장**할지는 이 파일이 정하지 않는다. 그건 storage.py 가 안다.
"""

import time

from app.core.config import EMBED_MODEL

_embeddings = None


def get_embeddings():
    """임베딩기를 한 번만 만들어 두고 계속 쓴다. 모델을 올리느라 몇 초 걸린다."""
    global _embeddings
    if _embeddings is not None:
        return _embeddings

    from langchain_huggingface import HuggingFaceEmbeddings

    _embeddings = HuggingFaceEmbeddings(
        model_name=EMBED_MODEL,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True, "batch_size": 64},
    )
    return _embeddings


def embed_documents(texts):
    """글 목록을 벡터 목록으로. 돌려주는 것: (벡터 목록, 걸린 초)"""
    started = time.perf_counter()
    vectors = get_embeddings().embed_documents(texts)
    return vectors, time.perf_counter() - started
