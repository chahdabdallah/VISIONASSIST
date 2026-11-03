import time

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def main():
    print("Loading multilingual embedding model...")

    start = time.perf_counter()
    model = SentenceTransformer(MODEL_NAME, device="cpu")
    load_time = time.perf_counter() - start

    sentences = [
        "The door is closed",
        "La porte est fermée",
        "A red car is parked outside",
    ]

    start = time.perf_counter()
    embeddings = model.encode(
        sentences,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    inference_time = time.perf_counter() - start

    assert embeddings.shape == (3, 384), (
        f"Unexpected embedding shape: {embeddings.shape}"
    )
    assert np.isfinite(embeddings).all()

    similarity = embeddings @ embeddings.T

    print("Model:", MODEL_NAME)
    print("Embedding shape:", embeddings.shape)
    print("Load time:", round(load_time, 3), "seconds")
    print("Inference time:", round(inference_time, 3), "seconds")
    print("Similarity matrix:")
    print(np.round(similarity, 3))

    print("Embedding inference: PASSED")


if __name__ == "__main__":
    main()
