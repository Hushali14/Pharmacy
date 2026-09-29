from __future__ import annotations
import io
import os
from PIL import Image

MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "ml_models", "neurovista_efficientnetb3_final.keras")
INPUT_SIZE = (240, 240)  # matches the model's InputLayer shape

# ⚠️ CLASS ORDER — set from how the training folders were named.
# Trained with folders ("normal", "papilledema") in that alphabetical
# order, so Keras assigned: class 0 = normal, class 1 = papilledema.
# The model's single sigmoid output is P(class 1) = P(papilledema).
# If a re-trained model ever uses a different folder order, flip this.
CLASS_0 = "Normal"
CLASS_1 = "Papilledema"

RISK_LEVEL = {
    "Papilledema": "High Risk",
    "Normal": "Safe",
}

_model = None  # lazy singleton — loading TensorFlow + the model takes a
                # few seconds, so we do it once on first use, not at import.


def _get_model():
    global _model
    if _model is None:
        import tensorflow as tf
        print("🧠 Loading papilledema detection model (first request only)...")
        _model = tf.keras.models.load_model(MODEL_PATH)
        print("✅ Papilledema model loaded")
    return _model


def predict_papilledema(image_bytes: bytes) -> dict:
    """Returns {"label", "confidence_pct", "risk", "raw_probability"}.
    confidence_pct is how confident the model is in whichever label it
    picked (not just raw P(normal))."""
    import numpy as np

    model = _get_model()
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize(INPUT_SIZE)
    arr = np.array(img, dtype="float32")            # model has its own
    arr = np.expand_dims(arr, axis=0)                # Rescaling/Normalization
    prob_class1 = float(model.predict(arr, verbose=0)[0][0])  # layers built in

    if prob_class1 >= 0.5:
        label = CLASS_1
        confidence = prob_class1
    else:
        label = CLASS_0
        confidence = 1 - prob_class1

    return {
        "label": label,
        "confidence_pct": round(confidence * 100, 1),
        "risk": RISK_LEVEL[label],
        "raw_probability": round(prob_class1, 4),
    }
