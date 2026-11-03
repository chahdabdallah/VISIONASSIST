# Local AI Sources and Attribution

## Selected configuration

- STT: Systran/faster-whisper-small, using faster-whisper/CTranslate2.
- Image VLM: Qwen2.5-VL 3B through local Ollama.
- English TTS: Piper en_US-ljspeech-medium.
- French TTS: Piper fr_FR-mls-medium.
- Earlier fr_FR-siwis-medium results are historical, not the final selection.

Exact tested identities and hashes are recorded in model_manifest.md and
voice_sources.json. No model weights are redistributed in this repository.

## STT

Systran model card identifies the converted Whisper checkpoint as MIT:
https://huggingface.co/Systran/faster-whisper-small

Original Whisper project and license:
https://github.com/openai/whisper
https://github.com/openai/whisper/blob/main/LICENSE

faster-whisper source and MIT license:
https://github.com/SYSTRAN/faster-whisper

CTranslate2 source and license:
https://github.com/OpenNMT/CTranslate2

Retain applicable copyright notices and license text if distributing software
or checkpoint copies.

## VLM

Tested Ollama artifact reports Apache License 2.0.
https://ollama.com/library/qwen2.5vl:3b

Upstream checkpoint:
https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct

Retain applicable Apache license and notices when redistributing artifacts.
The exact Ollama manifest digest is recorded separately.

## TTS runtime

Piper 1.8.0 installed metadata reports GPL-3.0-or-later.
https://github.com/OHF-Voice/piper1-gpl

Distribution of the runtime must comply with its GPL terms, including
applicable source and notice obligations. This record does not relicense
Piper or model assets.

## English voice

Voice: en_US-ljspeech-medium, published in rhasspy/piper-voices.
Model card and exact artifact source revision are recorded in the manifest.

Dataset: The LJ Speech Dataset (2017).
Creators: Keith Ito and Linda Johnson.
Source: https://keithito.com/LJ-Speech-Dataset/

The dataset publisher identifies its recordings and annotations as public
domain in the US. The voice repository identifies its general license as MIT.
Dataset terms and checkpoint/runtime terms are distinct.

## French voice

Voice: fr_FR-mls-medium, published in rhasspy/piper-voices.
Its model card reports training from scratch using Multilingual LibriSpeech.

Dataset: MLS: A Large-Scale Multilingual Dataset for Speech Research (2020).
Creators: Vineel Pratap, Qiantong Xu, Anuroop Sriram,
Gabriel Synnaeve and Ronan Collobert.
Source: https://www.openslr.org/94/
Paper: https://arxiv.org/abs/2012.03411
Dataset license: CC BY 4.0.
License: https://creativecommons.org/licenses/by/4.0/

The selected voice is a trained model, not a redistribution of the dataset.
No local weight modifications were made. Synthesis was performed with Piper.
Retain this attribution and the upstream model card with the model decision.

## Earlier French candidate

SIWIS medium was tested successfully but not selected after reviewing its
documented Lessac training ancestry. Its earlier measurements are retained
for transparency; they are not evidence that its licensing was approved.

## Test media

Speech recordings are local tester-supplied media and are not committed.
The synthetic VISIONASSIST TEST 27 sign was generated for this test.
The cup/notebook screenshot's original source/license is not documented:
its results remain exploratory and it must not be redistributed as an
approved licensed fixture until provenance is established.

## Remaining acceptance gates

French STT accuracy and some visual grounding cases remain unresolved.
The intended demonstration machine and teammate handoffs need confirmation.
The full multi-service integration and reviewed PR merge are not established
by the standalone smoke demo.
