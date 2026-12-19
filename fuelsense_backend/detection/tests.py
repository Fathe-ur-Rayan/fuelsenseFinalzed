from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Employee, FuelPrice, OTPRecord, QueueStatus, Station, UserProfile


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


class ComplianceAccountTests(TestCase):
    def test_signup_does_not_require_or_store_cnic(self):
        email = 'new-driver@example.com'
        otp = OTPRecord.objects.create(email=email, otp='123456', purpose='SIGNUP')

        response = self.client.post(
            '/api/auth/signup/',
            {
                'full_name': 'New Driver',
                'phone': '03000000002',
                'password': 'long-enough-password',
                'email': email,
                'otp': otp.otp,
            },
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 201)
        profile = UserProfile.objects.get(email=email)
        self.assertEqual(profile.phone, '03000000002')
        self.assertNotIn('cnic', [field.name for field in UserProfile._meta.fields])
        self.assertFalse(OTPRecord.objects.filter(pk=otp.pk).exists())

    def test_authenticated_deletion_preserves_station_and_employee_records(self):
        station = Station.objects.create(
            name='Retained station',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )
        employee = Employee.objects.create(station=station, name='Retained employee')
        reading = QueueStatus.objects.create(station=station, vehicle_count=8)
        user = User.objects.create_user(username='deletion-user', password='password')
        UserProfile.objects.create(
            user=user,
            phone='03000000003',
            email='deletion@example.com',
            is_station_owner=True,
            owned_station=station,
        )
        OTPRecord.objects.create(
            email='deletion@example.com',
            otp='123456',
            purpose='RESET',
        )
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.delete('/api/auth/account/')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertTrue(Station.objects.filter(pk=station.pk).exists())
        self.assertTrue(Employee.objects.filter(pk=employee.pk).exists())
        self.assertTrue(QueueStatus.objects.filter(pk=reading.pk).exists())
        self.assertFalse(OTPRecord.objects.filter(email='deletion@example.com').exists())

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_email_verified_deletion_preserves_station_operations(self):
        station = Station.objects.create(
            name='Web deletion station',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )
        employee = Employee.objects.create(station=station, name='Retained employee')
        user = User.objects.create_user(username='web-delete-user', password='password')
        UserProfile.objects.create(
            user=user,
            phone='03000000004',
            email='web-delete@example.com',
            is_station_owner=True,
            owned_station=station,
        )

        requested = self.client.post(
            '/api/auth/account-deletion/request/',
            {'email': 'web-delete@example.com'},
            content_type='application/json',
        )
        unknown_email = self.client.post(
            '/api/auth/account-deletion/request/',
            {'email': 'no-account@example.com'},
            content_type='application/json',
        )
        otp = OTPRecord.objects.get(email='web-delete@example.com', purpose='DELETE')
        confirmed = self.client.post(
            '/api/auth/account-deletion/confirm/',
            {'email': 'web-delete@example.com', 'otp': otp.otp},
            content_type='application/json',
        )

        self.assertEqual(requested.status_code, 200)
        self.assertNotIn('dev_otp', requested.json())
        self.assertEqual(requested.json(), unknown_email.json())
        self.assertEqual(confirmed.status_code, 200)
        self.assertFalse(User.objects.filter(pk=user.pk).exists())
        self.assertTrue(Station.objects.filter(pk=station.pk).exists())
        self.assertTrue(Employee.objects.filter(pk=employee.pk).exists())
        self.assertFalse(OTPRecord.objects.filter(email='web-delete@example.com').exists())

    def test_deletion_otp_is_limited_to_five_attempts(self):
        otp = OTPRecord.objects.create(
            email='attempt-limit@example.com',
            otp='123456',
            purpose='DELETE',
        )
        for _ in range(5):
            response = self.client.post(
                '/api/auth/account-deletion/confirm/',
                {'email': otp.email, 'otp': '000000'},
                content_type='application/json',
            )
            self.assertEqual(response.status_code, 400)
        response = self.client.post(
            '/api/auth/account-deletion/confirm/',
            {'email': otp.email, 'otp': otp.otp},
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)


class CurrentFuelPriceTests(TestCase):
    def test_endpoint_returns_latest_effective_official_prices(self):
        today = timezone.localdate()
        FuelPrice.objects.create(
            fuel_type='PETROL',
            price_per_liter='250.00',
            effective_from=today - timedelta(days=10),
        )
        FuelPrice.objects.create(
            fuel_type='PETROL',
            price_per_liter='275.50',
            effective_from=today,
            source_url='https://example.com/official-notice',
        )
        FuelPrice.objects.create(
            fuel_type='DIESEL',
            price_per_liter='290.00',
            effective_from=today + timedelta(days=1),
        )

        response = self.client.get('/api/fuel-prices/current/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['prices'], [{
            'fuel_type': 'PETROL',
            'name': 'Petrol RON 92',
            'price_per_liter': '275.50',
            'effective_from': today.isoformat(),
            'source_url': 'https://example.com/official-notice',
        }])

    def test_station_apis_do_not_claim_fuel_availability(self):
        Station.objects.create(
            name='No stock source',
            lat=33.6844,
            lng=73.0479,
            address='Test address',
        )

        response = self.client.get('/api/traffic/status/')

        self.assertEqual(response.status_code, 200)
        station_data = response.json()[0]
        self.assertNotIn('has_fuel', station_data)
        self.assertNotIn('fuel_prices', station_data)
