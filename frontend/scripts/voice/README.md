# Voix de l'assistance vocale

Les phrases sont dans `src/voice/guides.ts` et leurs traductions dans `src/locales/`. Leur son est
enregistré à l'avance : aucun texte ni aucune donnée n'est envoyé à un service de voix.

Après avoir changé une phrase ou une traduction, lancez `record.py` depuis `frontend/`. Il
n'enregistre que ce qui a changé, efface ce qui ne sert plus, et note le moment où commence chaque mot
(les durées viennent du modèle qui produit le son). `npm test` échoue si un son manque ou n'est plus à jour.

```sh
python3 -m venv /tmp/voix && . /tmp/voix/bin/activate
pip install --ignore-requires-python kokoro-onnx==0.6.1 misaki==0.9.4 num2words spacy onnx numpy \
  https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
mkdir -p /tmp/voix/modeles && cd /tmp/voix/modeles
curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
curl -L https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-de_DE-thorsten-high.tar.bz2 | tar xj
cd - && python scripts/voice/record.py --models /tmp/voix/modeles
```

Il faut aussi `ffmpeg`. Un mot mal prononcé se corrige dans `SAY`, en haut de `record.py`.

| Langues | Voix | Licence |
| --- | --- | --- |
| français, anglais, espagnol, italien, portugais (Brésil) | [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) : `ff_siwis`, `af_heart`, `ef_dora`, `if_sara`, `pf_dora` | Apache 2.0 |
| allemand | [Piper `thorsten` high](https://github.com/thorstenMueller/Thorsten-Voice) | données CC0 |

La voix française vient du corpus SIWIS (Yamagishi et al., CC BY 4.0), cité par les auteurs de Kokoro.
