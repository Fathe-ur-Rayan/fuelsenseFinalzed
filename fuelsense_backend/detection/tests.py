from django.test import TestCase, override_settings


class UpdateQueueApiKeyTests(TestCase):
    @override_settings(DETECTION_API_KEY='')
    def test_update_queue_rejects_requests_when_key_is_not_configured(self):
        response = self.client.post(
            '/api/update_queue/',
            data='{}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)
