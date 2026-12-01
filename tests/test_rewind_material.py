import json
from pathlib import Path

from tests.support import VenueTest


class RewindMaterialTests(VenueTest):
    def test_material_completes_as_an_ordinary_screening(self):
        source = Path(__file__).resolve().parents[1] / "samples" / "rewind.json"
        material = json.loads(source.read_text(encoding="utf-8"))
        venue = self.venue
        for film in material["films"]:
            scene = film["film_id"]
            with self.subTest(film=scene):
                venue.c("/film/register", **film)
                edition = venue.c("/release", film_id=scene, dialogue=material["dialogue"],
                                  narrations=material["narrations"])
                self.assertTrue(venue.open(scene, edition)["opened"])
                self.assertEqual(venue.order(screening_id=scene)["delivery"], "accepted")
                venue.calibrate([0], screening_id=scene)
                actions = [venue.tick(beat, "Q1" if beat == 2 else None, scene)
                           for beat in range(film["duration"])]
                self.assertEqual([row["action"] for row in actions[2:4]], ["started", "continued"])
                self.assertTrue(actions[-1]["finished"])
                report = venue.seal(scene)
                self.assertEqual(report["last_beat"], film["duration"] - 1)
                self.assertEqual([(row["cue_id"], row["beats"]) for row in report["playouts"]],
                                 [("Q1", [2, 3])])
                self.assertEqual(venue.c("/read", report_id=report["report_id"]), report)
