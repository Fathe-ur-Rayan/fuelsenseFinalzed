from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Employee, QueueStatus, Station, UserProfile


class UpdateQueueApiKeyTests(TestCase):
    @override_settings(DETECTION_API_KEY='')
    def test_update_queue_rejects_requests_when_key_is_not_configured(self):
        response = self.client.post(
            '/api/update_queue/',
            data='{}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 403)


class TrafficTrendIntervalTests(TestCase):
    def test_traffic_status_returns_smoothed_rate_from_minute_averages(self):
        station = Station.objects.create(
            name='Test station',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )
        window_end = timezone.now().replace(second=0, microsecond=0)
        previous_start = window_end - timedelta(minutes=10)
        recent_start = window_end - timedelta(minutes=5)
        samples = [
            (10, previous_start + timedelta(seconds=30)),
            (10, previous_start + timedelta(minutes=1, seconds=30)),
            (10, previous_start + timedelta(minutes=4, seconds=30)),
            (16, recent_start + timedelta(seconds=30)),
            (16, recent_start + timedelta(minutes=1, seconds=30)),
            (16, recent_start + timedelta(minutes=4, seconds=30)),
        ]
        for count, timestamp in samples:
            reading = QueueStatus.objects.create(
                station=station,
                vehicle_count=count,
            )
            QueueStatus.objects.filter(pk=reading.pk).update(timestamp=timestamp)

        response = self.client.get('/api/traffic/status/')

        self.assertEqual(response.status_code, 200)
        station_data = response.json()[0]
        self.assertEqual(station_data['trend'], 'GROWING')
        self.assertEqual(station_data['trend_available'], True)
        self.assertAlmostEqual(station_data['trend_rate_per_minute'], 1.2)

    def test_traffic_status_disables_forecast_when_recent_history_is_insufficient(self):
        station = Station.objects.create(
            name='Sparse station',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )
        QueueStatus.objects.create(station=station, vehicle_count=10)

        response = self.client.get('/api/traffic/status/')

        self.assertEqual(response.status_code, 200)
        station_data = response.json()[0]
        self.assertFalse(station_data['trend_available'])
        self.assertIsNone(station_data['trend_rate_per_minute'])

    def test_traffic_status_reports_negative_rate_when_queue_is_shrinking(self):
        station = Station.objects.create(
            name='Shrinking station',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )
        window_end = timezone.now().replace(second=0, microsecond=0)
        previous_start = window_end - timedelta(minutes=10)
        recent_start = window_end - timedelta(minutes=5)
        samples = [
            (20, previous_start + timedelta(seconds=30)),
            (20, previous_start + timedelta(minutes=1, seconds=30)),
            (20, previous_start + timedelta(minutes=4, seconds=30)),
            (10, recent_start + timedelta(seconds=30)),
            (10, recent_start + timedelta(minutes=1, seconds=30)),
            (10, recent_start + timedelta(minutes=4, seconds=30)),
        ]
        for count, timestamp in samples:
            reading = QueueStatus.objects.create(
                station=station,
                vehicle_count=count,
            )
            QueueStatus.objects.filter(pk=reading.pk).update(timestamp=timestamp)

        response = self.client.get('/api/traffic/status/')

        self.assertEqual(response.status_code, 200)
        station_data = response.json()[0]
        self.assertEqual(station_data['trend'], 'SHRINKING')
        self.assertAlmostEqual(station_data['trend_rate_per_minute'], -2)


class StationOwnerFeatureTests(TestCase):
    def setUp(self):
        self.station = Station.objects.create(
            name='Owner station',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )
        self.owner = User.objects.create_user(username='owner', password='password')
        UserProfile.objects.create(
            user=self.owner,
            phone='03000000001',
            cnic='1234567890123',
            is_station_owner=True,
            owned_station=self.station,
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_dashboard_returns_queue_data_for_own_station(self):
        QueueStatus.objects.create(station=self.station, vehicle_count=10)
        QueueStatus.objects.create(station=self.station, vehicle_count=20)

        response = self.client.get(f'/api/dashboard/{self.station.id}/overview/')

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['today']['avg_vehicles'], 15)
        self.assertEqual(data['monthly']['queue_readings'], 2)
        current_hour = timezone.localtime().hour
        hourly_reading = next(
            item for item in data['hourly_congestion']
            if item['hour'] == current_hour
        )
        self.assertEqual(hourly_reading['avg_vehicles'], 15)

    def test_dashboard_and_transaction_data_are_restricted_to_station_owner(self):
        other_station = Station.objects.create(
            name='Other station',
            lat=33.7000,
            lng=73.0000,
            address='Other address',
        )

        overview = self.client.get(f'/api/dashboard/{other_station.id}/overview/')
        transactions = self.client.get(
            f'/api/dashboard/{other_station.id}/transactions/',
        )

        self.assertEqual(overview.status_code, 403)
        self.assertEqual(transactions.status_code, 403)

    def test_owner_can_add_list_and_remove_employees(self):
        created = self.client.post(
            f'/api/dashboard/{self.station.id}/employees/',
            {'name': 'Test employee', 'shift': 'MORNING'},
            format='json',
        )

        self.assertEqual(created.status_code, 201)
        employee_id = created.json()['id']
        listed = self.client.get(f'/api/dashboard/{self.station.id}/employees/')
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()['employees'][0]['name'], 'Test employee')

        deleted = self.client.delete(
            f'/api/dashboard/{self.station.id}/employees/{employee_id}/',
        )

        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(Employee.objects.filter(pk=employee_id).exists())
