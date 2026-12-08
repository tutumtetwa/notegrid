import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DATABASE_URL"] = "sqlite://"  # in-memory database for tests
os.environ.pop("HF_TOKEN", None)

import app as notegrid  # noqa: E402


@pytest.fixture
def app():
    notegrid.app.config.update(TESTING=True)
    with notegrid.app.app_context():
        notegrid.db.drop_all()
        notegrid.db.create_all()
    yield notegrid.app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def other(app):
    return app.test_client()  # a second browser with its own cookie


LECTURE = """Photosynthesis is the process plants use to turn light energy into chemical energy.
It happens mainly in the chloroplasts of leaf cells, which contain the green pigment chlorophyll.
Chlorophyll absorbs red and blue light and reflects green light, which is why leaves look green.
In the light-dependent reactions, light energy splits water molecules and releases oxygen.
These reactions also make ATP and NADPH, which carry energy to the next stage.
In the Calvin cycle, the plant uses ATP and NADPH to fix carbon dioxide into glucose.
The glucose is used for energy or stored as starch for later.
My professor also mentioned the parking lot is closed on Friday.
Photosynthesis therefore links light energy, water and carbon dioxide to the sugar that feeds the plant."""
