"""
Reviews: 1-5 stars, comment, photos, for a place or a city, shared with all users.

Run from the project root:   python3 -m unittest -v
"""
import io
import logging
import os
import re
import unittest
from datetime import date, timedelta
from unittest import mock

from PIL import Image

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OPENTRIPMAP_API_KEY"] = "test-key"

import api_client                                   # noqa: E402
from app import app, limiter                        # noqa: E402
from models import db, Review, ReviewPhoto          # noqa: E402
from tests.test_routes import fake_api              # noqa: E402
from tests.test_trips import Browser                # noqa: E402

logging.disable(logging.CRITICAL)
limiter.enabled = False


def jpeg(size=(1200, 900), with_gps=False):
    image, out = Image.new("RGB", size, (30, 120, 200)), io.BytesIO()
    if with_gps:
        exif = Image.Exif()
        exif[0x8825] = {2: (33.0, 53.0, 0.0)}               # GPS position
        image.save(out, "JPEG", exif=exif)
    else:
        image.save(out, "JPEG")
    return out.getvalue()


def upload(data, name="photo.jpg"):
    return (io.BytesIO(data), name)


class ReviewTests(unittest.TestCase):

    def setUp(self):
        api_client.clear_cache()
        patcher = mock.patch("api_client.requests.get", side_effect=fake_api)
        patcher.start()
        self.addCleanup(patcher.stop)
        with app.app_context():                 # every test starts with no reviews
            for review in Review.query.all():
                db.session.delete(review)
            db.session.commit()
        self.alice = Browser()

    def review(self, who, rating="5", url="/place/W2/review", **extra):
        data = {"rating": rating, "comment": "Great museum", "display_name": "Alice"}
        data.update(extra)
        return who.post(url, data, page="/place/W2")

    def reviews(self, target="place", key="W2"):
        with app.app_context():
            return [(r.user.email, r.rating, r.comment, len(r.photos))
                    for r in Review.query.filter_by(target=target, target_key=key)]

    # ---------- write, show, update ----------
    def test_review_with_photo_shown_to_everyone(self):
        r = self.review(self.alice, photos=[upload(jpeg(with_gps=True))])
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.reviews(), [(self.alice.email, 5, "Great museum", 1)])

        visitor = app.test_client()                              # not logged in
        page = visitor.get("/place/W2").get_data(as_text=True)
        self.assertIn("Great museum", page)
        self.assertIn("Alice", page)
        self.assertNotIn(self.alice.email, page)                 # email never shown
        self.assertIn('aria-label="5 out of 5 stars"', page)
        photo_url = re.search(r'href="(/photos/\d+)"', page).group(1)
        r = visitor.get(photo_url)
        self.assertEqual((r.status_code, r.mimetype), (200, "image/jpeg"))
        self.assertEqual(dict(Image.open(io.BytesIO(r.data)).getexif()), {})   # GPS removed
        self.assertEqual(visitor.get(photo_url + "/thumb").status_code, 200)

    def test_one_review_per_user_edit_and_average(self):
        self.review(self.alice, "5")
        self.review(self.alice, "3", comment="Changed my mind")      # edit, not a 2nd review
        bob = Browser()
        self.review(bob, "4", display_name="Bob")
        self.assertEqual(sorted(r[1] for r in self.reviews()), [3, 4])
        page = app.test_client().get("/place/W2").get_data(as_text=True)
        self.assertIn("<strong>3.5</strong> · 2 reviews", page)

    def test_name_comes_from_the_api_not_the_browser(self):
        self.review(self.alice, place_name="<b>Fake name</b>")
        with app.app_context():
            self.assertEqual(Review.query.one().target_name, "National Museum")

    # ---------- validation ----------
    def test_invalid_reviews_are_not_saved(self):
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for extra in [{"rating": ""}, {"rating": "0"}, {"rating": "6"}, {"rating": "five"},
                      {"comment": "x" * 1001}, {"visited_on": tomorrow},
                      {"display_name": "<script>"}]:
            self.review(self.alice, **{"rating": "4", **extra})
        self.assertEqual(self.reviews(), [])

    def test_bad_photos_refused_and_nothing_saved(self):
        self.review(self.alice, photos=[upload(jpeg()), upload(b"<script>alert(1)</script>", "x.jpg")])
        self.assertEqual(self.reviews(), [])                         # all or nothing
        self.review(self.alice, photos=[upload(jpeg()) for _ in range(5)])
        self.assertEqual(self.reviews(), [])                         # 5 > 4 photos
        r = self.review(self.alice, photos=[upload(b"\0" * (26 * 1024 * 1024))])
        self.assertEqual(r.status_code, 413)                         # request too large

    def test_comment_is_escaped(self):
        self.review(self.alice, comment="<img src=x onerror=alert(1)>")
        page = app.test_client().get("/place/W2").get_data(as_text=True)
        self.assertNotIn("<img src=x onerror", page)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", page)

    # ---------- photos and deleting: only my own ----------
    def test_remove_photo_only_from_my_review(self):
        self.review(self.alice, photos=[upload(jpeg()), upload(jpeg())])
        bob = Browser()
        with app.app_context():
            alice_photo = ReviewPhoto.query.first().id
        self.review(bob, "2", remove_photo=str(alice_photo))          # tries to remove Alice's
        self.assertEqual(self.reviews()[0][3], 2)                     # still 2 photos
        self.review(self.alice, remove_photo=str(alice_photo))        # Alice removes her own
        self.assertEqual([r[3] for r in self.reviews() if r[0] == self.alice.email], [1])

    def test_delete_review_only_by_author(self):
        self.review(self.alice, photos=[upload(jpeg())])
        with app.app_context():
            review_id, photo_id = Review.query.one().id, ReviewPhoto.query.one().id
        self.assertEqual(Browser().post(f"/reviews/{review_id}/delete", {}).status_code, 403)
        self.alice.post(f"/reviews/{review_id}/delete", {})
        self.assertEqual(self.reviews(), [])
        self.assertEqual(app.test_client().get(f"/photos/{photo_id}").status_code, 404)

    def test_form_shown_only_when_logged_in(self):
        self.assertIn("Log in</a> to write a review",
                      app.test_client().get("/place/W2").get_data(as_text=True))
        page = self.alice.client.get("/place/W2").get_data(as_text=True)
        self.assertIn('name="rating"', page)
        self.assertIn('enctype="multipart/form-data"', page)
        self.review(self.alice)
        page = self.alice.client.get("/place/W2").get_data(as_text=True)
        self.assertIn("Edit your review", page)
        page = self.alice.client.get("/reviews/city?city=beirut").get_data(as_text=True)
        self.assertIn("Write a review", page)

    def test_login_and_csrf_required(self):
        anonymous = app.test_client()
        r = anonymous.post("/place/W2/review", data={"rating": "5"})
        self.assertEqual(r.status_code, 302)                         # CSRF / login
        r = self.alice.client.post("/place/W2/review", data={"rating": "5"})   # no token
        self.assertEqual(self.reviews(), [])

    # ---------- city reviews ----------
    def test_city_reviews(self):
        page = app.test_client().get("/reviews/city?city=beirut").get_data(as_text=True)
        self.assertIn("Beirut", page)
        self.assertIn("No reviews yet", page)
        self.alice.post("/reviews/city?city=beirut", {"rating": "4", "comment": "Lovely city"},
                        page="/reviews/city?city=beirut")
        self.assertEqual(self.reviews("city", "beirut|LB")[0][1:3], (4, "Lovely city"))
        results = app.test_client().get("/search?city=Beirut").get_data(as_text=True)
        self.assertIn("<strong>4.0</strong> · 1 review", results)
        self.assertEqual(app.test_client().get("/reviews/city?city=Qwertyzzz").status_code, 404)
        self.assertEqual(app.test_client().get("/reviews/city?city=%3Cb%3E").status_code, 404)


if __name__ == "__main__":
    unittest.main()
