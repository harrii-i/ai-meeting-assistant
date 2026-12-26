"""The recording-processing pipeline, run by the transcription worker.

The API imports only ``stages`` (to report progress). Heavy speech libraries are imported lazily
inside the speech engines, so importing this package stays cheap.
"""
