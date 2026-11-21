"""Preview-only private push acceptance; fixed synthetic nonce, no DB or Sandbox."""

from uuid import UUID

from pydantic import BaseModel
from vercel.queue import Topic, subscribe


class Probe(BaseModel):
    nonce: UUID


topic = Topic[Probe]("fea-core-queue-acceptance-v1")


@subscribe(topic=topic, consumer_group="fea-core-queue-acceptance-v1", max_concurrency=1, max_attempts=2)
async def accepted(probe: Probe) -> None:
    print("fea_queue_acceptance", str(probe.nonce), flush=True)
