"""Async job bus (Pub/Sub).

When a document is ingested, a processing job is published to the topic. A push
subscription delivers each job back to this service at the push endpoint, where
a worker turns it into rendered previews and applies any requested sharing.
Job context travels as message attributes.
"""

import json

from google.cloud import pubsub_v1


class JobBus:
    def __init__(self, settings) -> None:
        self._publisher = pubsub_v1.PublisherClient()
        self._topic = self._publisher.topic_path(
            settings.bus_project, settings.bus_topic
        )

    def publish(self, payload: dict, attributes: dict) -> None:
        data = json.dumps(payload).encode()
        attrs = {k: str(v) for k, v in attributes.items()}
        self._publisher.publish(self._topic, data, **attrs)
