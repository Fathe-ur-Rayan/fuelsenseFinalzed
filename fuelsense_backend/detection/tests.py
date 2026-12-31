from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from django.contrib.admin.sites import site as admin_site  # noqa: F401  (ensures admin is loaded)
from django.core.exceptions import ValidationError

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
            owner_approved=True,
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
            'source_is_notification': True,
            'age_days': 0,
            'is_current': True,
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



# ── Owner approval ────────────────────────────────────────────────────────────

class OwnerApprovalTests(TestCase):
    def setUp(self):
        self.station = Station.objects.create(
            name='Target station', lat=33.6844, lng=73.0479, address='Test address',
        )
        Employee.objects.create(
            station=self.station, name='Victim Employee', phone='03111111111',
        )
        self.api = APIClient()

    def _signup_owner(self, email='mallory@example.com', phone='03005550001', station_id=None):
        from . import otp_service
        record = otp_service.issue(email, otp_service.PURPOSE_SIGNUP)
        return self.api.post('/api/auth/signup/', {
            'full_name': 'Mallory Owner', 'phone': phone, 'email': email,
            'password': 'a-long-password', 'otp': record.otp,
            'role': 'owner',
            'station_id': station_id if station_id is not None else self.station.id,
        }, format='json')

    def test_owner_signup_is_pending_and_gets_no_owner_access(self):
        response = self._signup_owner()
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data['owner_status'], 'PENDING')
        self.assertFalse(data['is_station_owner'])
        self.assertIsNone(data['owned_station_id'])

        profile = UserProfile.objects.get(email='mallory@example.com')
        self.assertTrue(profile.is_station_owner)      # the request is recorded
        self.assertFalse(profile.owner_approved)       # but not granted

        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + data['access'])
        base = f'/api/dashboard/{self.station.id}'
        self.assertEqual(self.api.get(f'{base}/employees/').status_code, 403)
        self.assertEqual(
            self.api.post(f'{base}/employees/', {'name': 'Fake'}, format='json').status_code, 403,
        )
        employee = Employee.objects.get(station=self.station)
        self.assertEqual(self.api.delete(f'{base}/employees/{employee.id}/').status_code, 403)
        self.assertEqual(self.api.get(f'{base}/overview/').status_code, 403)
        self.assertEqual(self.api.get(f'{base}/transactions/').status_code, 403)
        self.assertTrue(Employee.objects.filter(pk=employee.pk).exists())

    def test_login_and_profile_report_pending_status_without_owner_flags(self):
        self._signup_owner()
        login = self.api.post('/api/auth/login/', {
            'identifier': 'mallory@example.com', 'password': 'a-long-password',
        }, format='json')
        self.assertEqual(login.status_code, 200)
        body = login.json()
        self.assertEqual(body['owner_status'], 'PENDING')
        self.assertFalse(body['is_station_owner'])
        self.assertIsNone(body['owned_station_id'])

        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + body['access'])
        profile = self.api.get('/api/auth/profile/').json()
        self.assertEqual(profile['owner_status'], 'PENDING')
        self.assertFalse(profile['is_station_owner'])

    def test_approved_owner_gets_access_only_to_their_own_station(self):
        self._signup_owner()
        UserProfile.objects.filter(email='mallory@example.com').update(owner_approved=True)
        login = self.api.post('/api/auth/login/', {
            'identifier': 'mallory@example.com', 'password': 'a-long-password',
        }, format='json').json()
        self.assertEqual(login['owner_status'], 'APPROVED')
        self.assertTrue(login['is_station_owner'])
        self.assertEqual(login['owned_station_id'], self.station.id)

        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + login['access'])
        mine = self.api.get(f'/api/dashboard/{self.station.id}/employees/')
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(mine.json()['employees'][0]['name'], 'Victim Employee')

        other = Station.objects.create(name='Other', lat=1, lng=1, address='x')
        self.assertEqual(self.api.get(f'/api/dashboard/{other.id}/employees/').status_code, 403)

    def test_owner_signup_requires_a_real_active_station(self):
        self.assertEqual(self._signup_owner(station_id=99999).status_code, 400)
        self.station.is_active = False
        self.station.save()
        self.assertEqual(
            self._signup_owner(email='b@example.com', phone='03005550002').status_code, 400,
        )
        self.assertFalse(UserProfile.objects.filter(email__in=['mallory@example.com', 'b@example.com']).exists())

    def test_admin_can_approve_and_reject_owner_requests(self):
        self._signup_owner()
        profile = UserProfile.objects.get(email='mallory@example.com')
        admin_user = User.objects.create_superuser('boss', 'boss@example.com', 'boss-password')
        self.client.force_login(admin_user)

        changelist = self.client.get('/admin/detection/userprofile/')
        self.assertEqual(changelist.status_code, 200)

        response = self.client.post('/admin/detection/userprofile/', {
            'action': 'approve_owners', '_selected_action': [profile.pk],
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        profile.refresh_from_db()
        self.assertTrue(profile.owner_approved)
        self.assertIsNotNone(profile.owner_approved_at)
        self.assertEqual(profile.owner_status, 'APPROVED')

        self.client.post('/admin/detection/userprofile/', {
            'action': 'reject_owners', '_selected_action': [profile.pk],
        }, follow=True)
        profile.refresh_from_db()
        self.assertFalse(profile.is_station_owner)
        self.assertFalse(profile.owner_approved)
        self.assertIsNone(profile.owned_station_id)
        self.assertEqual(profile.owner_status, 'NONE')

    def test_driver_signup_is_unaffected(self):
        from . import otp_service
        record = otp_service.issue('driver@example.com', otp_service.PURPOSE_SIGNUP)
        response = self.api.post('/api/auth/signup/', {
            'full_name': 'Dan Driver', 'phone': '03005550009', 'email': 'driver@example.com',
            'password': 'a-long-password', 'otp': record.otp,
        }, format='json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['owner_status'], 'NONE')


# ── Stale queue data ──────────────────────────────────────────────────────────

class StaleQueueDataTests(TestCase):
    def setUp(self):
        self.station = Station.objects.create(
            name='Quiet station', lat=33.6844, lng=73.0479, address='Test address', total_pumps=2,
        )

    def _reading(self, count, age):
        q = QueueStatus.objects.create(station=self.station, vehicle_count=count)
        QueueStatus.objects.filter(pk=q.pk).update(timestamp=timezone.now() - age)

    def _station_row(self, url='/api/traffic/status/'):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.json()[0]

    def test_fresh_reading_is_live(self):
        self._reading(8, timedelta(seconds=20))
        row = self._station_row()
        self.assertTrue(row['live'])
        self.assertEqual(row['data_status'], 'LIVE')
        self.assertEqual(row['status'], 'GREEN')
        self.assertEqual(row['vehicles'], 8)
        self.assertEqual(row['wait_minutes'], 8)

    def test_reading_from_38_days_ago_is_not_shown_as_green_zero(self):
        self._reading(0, timedelta(hours=926))
        row = self._station_row()
        self.assertFalse(row['live'])
        self.assertEqual(row['data_status'], 'STALE')
        self.assertEqual(row['status'], 'UNKNOWN')
        self.assertIsNone(row['wait_minutes'])
        self.assertEqual(row['last_updated'], '38 days ago')
        self.assertFalse(row['trend_available'])

    def test_station_with_no_readings_has_no_data(self):
        row = self._station_row()
        self.assertFalse(row['live'])
        self.assertEqual(row['data_status'], 'NO_DATA')
        self.assertEqual(row['status'], 'UNKNOWN')
        self.assertIsNone(row['last_updated'])

    @override_settings(LIVE_DATA_MAX_AGE_SECONDS=60)
    def test_threshold_is_configurable(self):
        self._reading(30, timedelta(seconds=90))
        self.assertEqual(self._station_row()['data_status'], 'STALE')

    def test_nearby_and_single_station_endpoints_use_the_same_rule(self):
        self._reading(4, timedelta(days=3))
        nearby = self._station_row('/api/stations/nearby/?lat=33.6844&lng=73.0479&radius=5')
        self.assertEqual(nearby['status'], 'UNKNOWN')
        self.assertFalse(nearby['live'])
        single = self.client.get(f'/api/stations/{self.station.id}/status/').json()
        self.assertEqual(single['status'], 'UNKNOWN')
        self.assertFalse(single['live'])


# ── Fuel price source ─────────────────────────────────────────────────────────

class FuelPriceSourceTests(TestCase):
    def test_every_price_has_a_link_and_the_response_has_a_disclaimer(self):
        today = timezone.localdate()
        FuelPrice.objects.create(fuel_type='PETROL', price_per_liter='300.00', effective_from=today)
        data = self.client.get('/api/fuel-prices/current/').json()
        price = data['prices'][0]
        self.assertEqual(price['source_url'], 'https://www.ogra.org.pk/price-publications')
        self.assertFalse(price['source_is_notification'])
        self.assertEqual(data['official_source_url'], 'https://www.ogra.org.pk/price-publications')
        self.assertIn('OGRA', data['disclaimer'])

    def test_old_prices_are_flagged_as_not_current(self):
        today = timezone.localdate()
        FuelPrice.objects.create(
            fuel_type='PETROL', price_per_liter='300.00',
            effective_from=today - timedelta(days=9),
            source_url='https://www.ogra.org.pk/notified-petroleum-prices',
        )
        price = self.client.get('/api/fuel-prices/current/').json()['prices'][0]
        self.assertEqual(price['age_days'], 9)
        self.assertFalse(price['is_current'])
        self.assertTrue(price['source_is_notification'])

    def test_admin_requires_an_official_https_source(self):
        def make(url):
            return FuelPrice(
                fuel_type='PETROL', price_per_liter='300.00',
                effective_from=timezone.localdate(), source_url=url,
            )

        for good in (
            'https://www.ogra.org.pk/notified-petroleum-prices',
            'https://ogra.org.pk/price-publications',
            'https://pid.gov.pk/site/press_detail/28098',
        ):
            make(good).full_clean()          # no error

        for bad in (
            '', 'http://www.ogra.org.pk/price-publications',
            'https://example.com/official-notice', 'https://ogra.org.pk.evil.com/x',
            'https://notogra.org.pk/x',
        ):
            with self.assertRaises(ValidationError, msg=bad):
                make(bad).full_clean()
