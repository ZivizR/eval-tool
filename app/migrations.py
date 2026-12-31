from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session, selectinload

from app.models import Criterion, Score
from app.services import matching_legacy_band, update_band_ranges


def upgrade_scoring_data(db: Session) -> None:
    columns = {column["name"] for column in inspect(db.get_bind()).get_columns("scores")}
    if "guidance_label" not in columns:
        db.execute(text("ALTER TABLE scores ADD COLUMN guidance_label VARCHAR(40)"))
    if "guidance_description" not in columns:
        db.execute(text("ALTER TABLE scores ADD COLUMN guidance_description TEXT"))

    db.expire_all()
    scores = db.scalars(
        select(Score).options(
            selectinload(Score.criterion).selectinload(Criterion.bands)
        )
    ).all()
    for score in scores:
        if score.guidance_label is None:
            band = matching_legacy_band(score.criterion, score.points)
            if band is not None:
                score.guidance_label = band.label
                score.guidance_description = band.description

    criteria = db.scalars(
        select(Criterion).options(selectinload(Criterion.bands))
    ).all()
    for criterion in criteria:
        update_band_ranges(criterion)
    db.commit()
