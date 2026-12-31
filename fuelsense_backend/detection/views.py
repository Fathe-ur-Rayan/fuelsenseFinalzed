from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.contrib.auth.models import User
from django.contrib.auth import authenticate
from django.utils import timezone
from django.conf import settings
from datetime import timedelta
from django.db.models import Avg
from django.db.models.functions import TruncMinute
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.throttling import AnonRateThrottle
import json, math
import logging
from django.db import IntegrityError, transaction
from .models import Station, QueueStatus, UserProfile, FuelTransaction, Employee, FuelPrice, OTPRecord
from . import otp_service

logger = logging.getLogger(__name__)


class AccountDeletionThrottle(AnonRateThrottle):
    rate = '10/hour'


def haversine(lat1, lng1, lat2, lng2):
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlng/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def _digits(value):
    return ''.join(ch for ch in str(value or '') if ch.isdigit())


def _normalize_phone(raw):
    """Store every number in the local 03XXXXXXXXX form."""
    digits = _digits(raw)
    if digits.startswith('92'):
        digits = '0' + digits[2:]
    elif digits and not digits.startswith('0'):
        digits = '0' + digits
    return digits


def _phone_variants(phone):
    """Every form a phone number may have been saved under.

    Lets members who registered before numbers were normalised still sign in.
    """
    digits = _digits(phone)
    local = _normalize_phone(digits)
    candidates = [phone, digits, local]
    if len(local) == 11:
        candidates += [local[1:], '92' + local[1:], '+92' + local[1:]]
    seen, ordered = set(), []
    for candidate in candidates:
        if candidate and candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)
    return ordered


def _login_candidates(identifier):
    """Usernames to try, in order, for a phone number or email address."""
    identifier = identifier.strip()
    if '@' in identifier:
        profile = UserProfile.objects.filter(email__iexact=identifier).select_related('user').first()
        return [profile.user.username] if profile else [identifier]
    variants = _phone_variants(identifier)
    stored = list(User.objects.filter(username__in=variants).values_list('username', flat=True))
    return stored or [identifier]


def _otp_response(record, delivered, failure, message):
    """Shared response for the two `send code` endpoints.

    With OTP_DEV_MODE on the code travels back in the response so the flow can
    be tested without a working mailbox; with it off a delivery failure is a
    hard error instead of a silent one.
    """
    if not delivered and not getattr(settings, 'OTP_DEV_MODE', False):
        return JsonResponse({'error': f'Could not send the email. {failure}'}, status=502)
    payload = {'message': message}
    code = otp_service.dev_code(record)
    if code:
        payload['dev_otp'] = code
        if not delivered:
            payload['warning'] = f'Email delivery failed ({failure}). OTP_DEV_MODE is on, so the code is in this response.'
    return JsonResponse(payload)


def _tokens(user):
    refresh = RefreshToken.for_user(user)
    return {'access': str(refresh.access_token), 'refresh': str(refresh)}


def _get_trend(station):
    now = timezone.now()
    statuses = list(
        QueueStatus.objects.filter(station=station).order_by('-timestamp')[:2]
    )
    if len(statuses) == 2:
        diff = statuses[0].vehicle_count - statuses[1].vehicle_count
        interval_seconds = max(
            0,
            (statuses[0].timestamp - statuses[1].timestamp).total_seconds(),
        )
    else:
        diff = 0
        interval_seconds = None

    window_end = now.replace(second=0, microsecond=0)
    recent_start = window_end - timedelta(minutes=5)
    previous_start = window_end - timedelta(minutes=10)
    minute_averages = (
        QueueStatus.objects.filter(
            station=station,
            timestamp__gte=previous_start,
            timestamp__lt=window_end,
        )
        .annotate(sample_minute=TruncMinute('timestamp'))
        .values('sample_minute')
        .annotate(avg_vehicles=Avg('vehicle_count'))
    )

    cutoff_minute = int(window_end.timestamp() // 60)
    recent_start_minute = int(recent_start.timestamp() // 60)
    recent_values = []
    previous_values = []
    for row in minute_averages:
        sample_minute = int(row['sample_minute'].timestamp() // 60)
        if recent_start_minute <= sample_minute < cutoff_minute:
            recent_values.append(row['avg_vehicles'])
        elif cutoff_minute - 10 <= sample_minute < recent_start_minute:
            previous_values.append(row['avg_vehicles'])

    trend_available = (
        len(previous_values) >= 3
        and len(recent_values) >= 3
        and bool(statuses)
        and timedelta(0) <= now - statuses[0].timestamp <= timedelta(minutes=2)
    )
    if not trend_available:
        return 'STABLE', diff, interval_seconds, None, False

    previous_average = sum(previous_values) / len(previous_values)
    recent_average = sum(recent_values) / len(recent_values)
    rate_per_minute = (recent_average - previous_average) / 5
    if recent_average > previous_average * 1.3:
        trend = 'GROWING'
    elif recent_average < previous_average * 0.7:
        trend = 'SHRINKING'
    else:
        trend = 'STABLE'
    return trend, diff, interval_seconds, rate_per_minute, True


def _user_owns_station(user, station):
    """True only for an owner whose request for THIS station was approved.

    Picking a station at signup is just a request. Staff records, phone numbers
    and the owner dashboard stay locked until an administrator approves it.
    """
    return UserProfile.objects.filter(
        user=user,
        is_station_owner=True,
        owner_approved=True,
        owned_station=station,
    ).exists()


def _account_payload(user, profile):
    """Account fields shared by signup, login and profile responses.

    is_station_owner / owned_station_id are only set for APPROVED owners, so a
    pending request can never route the app to the owner dashboard.
    """
    approved = profile.owner_status == 'APPROVED'
    return {
        'user_id': user.id,
        'full_name': user.get_full_name(),
        'phone': profile.phone,
        'email': profile.email,
        'is_station_owner': approved,
        'owned_station_id': profile.owned_station_id if approved else None,
        'owner_status': profile.owner_status,
    }


def _seconds_ago(timestamp):
    if not timestamp:
        return None
    diff = (timezone.now() - timestamp).total_seconds()
    if diff < 60:
        return f"{int(diff)} seconds ago"
    elif diff < 3600:
        return f"{int(diff // 60)} min ago"
    elif diff < 48 * 3600:
        return f"{int(diff // 3600)} hr ago"
    else:
        return f"{int(diff // 86400)} days ago"


def _live_snapshot(station, latest=None):
    """Queue fields for a station, never presenting an old count as current.

    A station only counts as live when its newest reading is at most
    LIVE_DATA_MAX_AGE_SECONDS old. Otherwise vehicles/wait are not reported as
    real values and the status is UNKNOWN, so the app shows "No live data"
    instead of a stale '0 vehicles / green'.
    """
    if latest is None:
        latest = QueueStatus.objects.filter(station=station).first()
    age = None
    if latest is not None:
        age = max(0, int((timezone.now() - latest.timestamp).total_seconds()))
    live = age is not None and age <= settings.LIVE_DATA_MAX_AGE_SECONDS
    if live:
        count, level = latest.vehicle_count, latest.congestion_level
        wait = (count * 2) // max(station.total_pumps, 1)
        data_status = 'LIVE'
    else:
        count, level, wait = 0, 'UNKNOWN', None
        data_status = 'STALE' if latest is not None else 'NO_DATA'
    return {
        'vehicles': count,
        'status': level,
        'wait_minutes': wait,
        'live': live,
        'data_status': data_status,
        'data_age_seconds': age,
        'last_updated': _seconds_ago(latest.timestamp if latest else None),
    }


@api_view(['POST'])
@permission_classes([AllowAny])
def send_signup_otp(request):
    """Email a 6-digit verification code to a new signup."""
    email = (request.data.get('email') or '').strip().lower()
    if '@' not in email or '.' not in email.split('@')[-1]:
        return JsonResponse({'error': 'Enter a valid email address'}, status=400)
    if UserProfile.objects.filter(email__iexact=email).exists():
        return JsonResponse({'error': 'That email is already registered'}, status=400)

    record = otp_service.issue(email, otp_service.PURPOSE_SIGNUP)
    delivered, failure = otp_service.deliver(record)
    return _otp_response(record, delivered, failure, f'Verification code sent to {email}')


@api_view(['POST'])
@permission_classes([AllowAny])
def verify_signup_otp(request):
    """Check a signup code without consuming it - signup consumes it.

    Re-checking at signup keeps the code single-use while still letting the app
    confirm the address before asking for a password.
    """
    email = (request.data.get('email') or '').strip().lower()
    code = (request.data.get('otp') or '').strip()
    record, error = otp_service.check(email, code, otp_service.PURPOSE_SIGNUP)
    if error:
        return JsonResponse({'error': error}, status=400)
    return JsonResponse({'verified': True, 'email': email})


@api_view(['POST'])
@permission_classes([AllowAny])
def request_password_reset(request):
    email = (request.data.get('email') or '').strip().lower()
    if '@' not in email or '.' not in email.split('@')[-1]:
        return JsonResponse({'error': 'Enter a valid email address'}, status=400)
    if not UserProfile.objects.filter(email__iexact=email).exists():
        return JsonResponse({'error': 'No account found with this email'}, status=404)
    last = OTPRecord.objects.filter(email=email, purpose='RESET').order_by('-created_at').first()
    if last and (timezone.now() - last.created_at).total_seconds() < 60:
        wait = 60 - int((timezone.now() - last.created_at).total_seconds())
        return JsonResponse({'error': f'Please wait {wait}s before requesting another OTP'}, status=429)
    OTPRecord.objects.filter(email=email, purpose='RESET', is_used=False).update(is_used=True)
    
    if not UserProfile.objects.filter(email__iexact=email).exists():
        return JsonResponse({'error': 'No account found with this email'}, status=404)

    record = otp_service.issue(email, otp_service.PURPOSE_RESET)
    delivered, failure = otp_service.deliver(record)
    return _otp_response(record, delivered, failure, f'Reset code sent to {email}')


@api_view(['POST'])
@permission_classes([AllowAny])
def reset_password(request):
    email        = (request.data.get('email') or '').strip().lower()
    code         = (request.data.get('otp') or '').strip()
    new_password = request.data.get('new_password') or ''
    if not all([email, code, new_password]):
        return JsonResponse({'error': 'Email, code and new password are required'}, status=400)
    if len(new_password) < 8:
        return JsonResponse({'error': 'Password must be at least 8 characters'}, status=400)

    record, error = otp_service.check(email, code, otp_service.PURPOSE_RESET)
    if error:
        return JsonResponse({'error': error}, status=400)

    profile = UserProfile.objects.filter(email__iexact=email).select_related('user').first()
    if profile is None:
        return JsonResponse({'error': 'No account found with this email'}, status=404)

    user = profile.user
    user.set_password(new_password)
    user.save(update_fields=['password'])
    otp_service.consume(record)
    return JsonResponse({'message': 'Password reset successful'})


@api_view(['POST'])
@permission_classes([AllowAny])
def signup(request):
    """Create an account. Requires the 6-digit code emailed to the address.

    The code is checked here as well as at verify-signup-otp, and is consumed
    only once the account has actually been created, so a failed signup never
    costs the member their code.
    """
    data      = request.data
    full_name = (data.get('full_name') or '').strip()
    phone     = _normalize_phone(data.get('phone'))
    password  = data.get('password') or ''
    email     = (data.get('email') or '').strip().lower()
    code      = (data.get('otp') or '').strip()

    if not all([full_name, phone, password, email, code]):
        return JsonResponse(
            {'error': 'Name, phone, email, password and the verification code are all required'},
            status=400,
        )
    if len(phone) != 11:
        return JsonResponse({'error': 'Enter a valid 11-digit phone number'}, status=400)
    if len(password) < 8:
        return JsonResponse({'error': 'Password must be at least 8 characters'}, status=400)

    record, error = otp_service.check(email, code, otp_service.PURPOSE_SIGNUP)
    if error:
        return JsonResponse({'error': error}, status=400)

    if UserProfile.objects.filter(phone__in=_phone_variants(phone)).exists():
        return JsonResponse({'error': 'That phone number is already registered'}, status=400)
    if UserProfile.objects.filter(email__iexact=email).exists():
        return JsonResponse({'error': 'That email is already registered'}, status=400)

    parts      = full_name.split(' ', 1)
    role       = data.get('role', 'driver')
    station_id = data.get('station_id')
    is_owner   = (role == 'owner')
    if is_owner:
        # Owner signup is only a REQUEST for a real station; it is approved
        # by an administrator before any owner access is granted.
        try:
            station_id = int(station_id)
        except (TypeError, ValueError):
            return JsonResponse({'error': 'Select your station to request owner access'}, status=400)
        if not Station.objects.filter(id=station_id, is_active=True).exists():
            return JsonResponse({'error': 'That station does not exist'}, status=400)

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=phone, password=password, email=email,
                first_name=parts[0], last_name=parts[1] if len(parts) > 1 else '',
            )
            # is_phone_verified stays False: the phone number is not verified,
            # the email address is, and that is what the OTP record proves.
            profile = UserProfile.objects.create(
                user=user, phone=phone, email=email,
                is_station_owner=is_owner,
                owned_station_id=station_id if is_owner else None,
                owner_approved=False,
            )
            otp_service.consume(record)
    except IntegrityError:
        return JsonResponse({'error': 'That phone number or email is already registered'}, status=400)

    message = 'Account created'
    if is_owner:
        message = ('Account created. Your station owner request is waiting for '
                   'approval; owner tools unlock once it is approved.')
    return JsonResponse(
        {'message': message, **_account_payload(user, profile), **_tokens(user)},
        status=201,
    )


@api_view(['POST'])
@permission_classes([AllowAny])
def login_view(request):
    """Sign in with a phone number or an email address."""
    identifier = (request.data.get('identifier') or request.data.get('phone') or '').strip()
    password   = request.data.get('password') or ''
    if not identifier or not password:
        return JsonResponse({'error': 'Phone/email and password are required'}, status=400)

    user = None
    for username in _login_candidates(identifier):
        user = authenticate(username=username, password=password)
        if user is not None:
            break
    if user is None:
        return JsonResponse({'error': 'Incorrect phone/email or password'}, status=401)
    if not user.is_active:
        return JsonResponse({'error': 'This account has been disabled'}, status=403)

    profile = UserProfile.objects.filter(user=user).first()
    if profile is None:
        return JsonResponse({'error': 'Account setup is incomplete'}, status=400)

    return JsonResponse({**_account_payload(user, profile), **_tokens(user)})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def my_profile(request):
    return JsonResponse(_account_payload(request.user, request.user.profile))


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_my_account(request):
    user = request.user
    email = getattr(getattr(user, 'profile', None), 'email', None) or user.email
    if email:
        OTPRecord.objects.filter(email__iexact=email).delete()
    user.delete()
    return JsonResponse({
        'message': (
            'Account deleted. Station, queue-history and employee records are '
            'preserved for station operations.'
        ),
    })


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([AccountDeletionThrottle])
def request_account_deletion(request):
    email = (request.data.get('email') or '').strip().lower()
    if '@' not in email or '.' not in email.split('@')[-1]:
        return JsonResponse({'error': 'Enter a valid email address'}, status=400)

    recent = OTPRecord.objects.filter(
        email__iexact=email,
        purpose=otp_service.PURPOSE_DELETE,
        created_at__gte=timezone.now() - timedelta(seconds=60),
    ).exists()
    profile = UserProfile.objects.filter(email__iexact=email).first()
    if profile and not recent:
        record = otp_service.issue(email, otp_service.PURPOSE_DELETE)
        delivered, failure = otp_service.deliver(record)
        if not delivered:
            logger.error('Account deletion OTP delivery failed: %s', failure)

    return JsonResponse({
        'message': (
            'If an account exists for this email, a verification code has '
            'been sent. Check your inbox and spam folder.'
        ),
    })


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([AccountDeletionThrottle])
def confirm_account_deletion(request):
    email = (request.data.get('email') or '').strip().lower()
    code = (request.data.get('otp') or '').strip()
    record, error = otp_service.check(email, code, otp_service.PURPOSE_DELETE)
    if error:
        return JsonResponse({'error': error}, status=400)

    profile = UserProfile.objects.filter(email__iexact=email).select_related('user').first()
    if profile is None:
        otp_service.consume(record)
        return JsonResponse({'error': 'No deletable account was found for this code'}, status=404)

    user = profile.user
    OTPRecord.objects.filter(email__iexact=email).delete()
    user.delete()
    return JsonResponse({
        'message': (
            'Account deleted. Station, queue-history and employee records are '
            'preserved for station operations.'
        ),
    })


@csrf_exempt
def update_queue(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST only'}, status=405)
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    api_key = getattr(settings, 'DETECTION_API_KEY', '')
    if not api_key or data.get('api_key') != api_key:
        return JsonResponse({'error': 'Invalid API key'}, status=403)
    try:
        station = Station.objects.get(id=data['station_id'])
    except Station.DoesNotExist:
        return JsonResponse({'error': f"Station {data['station_id']} not found"}, status=404)
    count = int(data.get('vehicle_count', 0))
    qs    = QueueStatus.objects.create(station=station, vehicle_count=count)
    return JsonResponse({'status': 'ok', 'station': station.name, 'vehicles': count, 'congestion': qs.congestion_level})


@api_view(['GET'])
@permission_classes([AllowAny])
def traffic_status(request):
    stations = Station.objects.filter(is_active=True)
    result = []
    for s in stations:
        snap = _live_snapshot(s)
        trend, diff, interval_seconds, rate, trend_available = _get_trend(s)
        statuses = QueueStatus.objects.filter(station=s).order_by('-timestamp')[:2]
        prev_count = statuses[1].vehicle_count if len(statuses) >= 2 else snap['vehicles']
        result.append({
            'id': s.id,
            'name': s.name,
            'lat': s.lat,
            'lng': s.lng,
            'address': s.address,
            'previous_vehicles': prev_count,
            'trend': trend,
            'trend_diff': diff,
            'trend_interval_seconds': interval_seconds,
            'trend_rate_per_minute': rate,
            'trend_available': trend_available,
            'total_pumps': s.total_pumps,
            **snap,
        })
    return JsonResponse(result, safe=False)


@api_view(['GET'])
@permission_classes([AllowAny])
def nearby_stations(request):
    lat    = float(request.GET.get('lat', 33.6844))
    lng    = float(request.GET.get('lng', 73.0479))
    radius = float(request.GET.get('radius', 10))
    result = []
    for s in Station.objects.filter(is_active=True):
        dist = haversine(lat, lng, s.lat, s.lng)
        if dist <= radius:
            trend, diff, interval_seconds, rate, trend_available = _get_trend(s)
            result.append({
                'id': s.id, 'name': s.name, 'lat': s.lat, 'lng': s.lng,
                'address': s.address,
                'trend': trend, 'trend_diff': diff,
                'trend_interval_seconds': interval_seconds,
                'trend_rate_per_minute': rate,
                'trend_available': trend_available,
                'distance_km': round(dist, 2), 'total_pumps': s.total_pumps,
                **_live_snapshot(s),
            })
    result.sort(key=lambda x: x['distance_km'])
    return JsonResponse(result, safe=False)


@api_view(['GET'])
@permission_classes([AllowAny])
def current_fuel_prices(request):
    today = timezone.localdate()
    latest_by_type = {}
    for price in FuelPrice.objects.filter(effective_from__lte=today).order_by(
        'fuel_type', '-effective_from'
    ):
        latest_by_type.setdefault(price.fuel_type, price)

    official_url = settings.OFFICIAL_FUEL_PRICE_URL
    prices = []
    for price in latest_by_type.values():
        age_days = (today - price.effective_from).days
        prices.append({
            'fuel_type': price.fuel_type,
            'name': price.get_fuel_type_display(),
            'price_per_liter': str(price.price_per_liter),
            'effective_from': price.effective_from.isoformat(),
            # Every price carries a link: its own notification when one was
            # recorded, otherwise OGRA's official price page.
            'source_url': price.source_url or official_url,
            'source_is_notification': bool(price.source_url),
            'age_days': age_days,
            'is_current': age_days <= settings.FUEL_PRICE_MAX_AGE_DAYS,
        })
    return JsonResponse({
        'prices': prices,
        'official_source_url': official_url,
        'disclaimer': (
            'Fuel prices are set by the Government of Pakistan and published '
            'by OGRA. FuelSense only displays them; always check the official '
            'notification for the current rate.'
        ),
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def station_status(request, station_id):
    try:
        s = Station.objects.get(id=station_id)
    except Station.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    trend, diff, interval_seconds, rate, trend_available = _get_trend(s)
    return JsonResponse({
        'id': s.id, 'name': s.name,
        'trend': trend, 'trend_diff': diff,
        'trend_interval_seconds': interval_seconds,
        'trend_rate_per_minute': rate,
        'trend_available': trend_available,
        **_live_snapshot(s),
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def station_history(request, station_id):
    try:
        s = Station.objects.get(id=station_id)
    except Station.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    since   = timezone.now() - timedelta(hours=24)
    history = QueueStatus.objects.filter(station=s, timestamp__gte=since).order_by('timestamp')
    return JsonResponse({'station': s.name, 'data': [
        {'time': str(h.timestamp), 'count': h.vehicle_count, 'status': h.congestion_level}
        for h in history
    ]})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard_overview(request, station_id):
    try:
        s = Station.objects.get(id=station_id)
    except Station.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    if not _user_owns_station(request.user, s):
        return JsonResponse({'error': 'Not authorized'}, status=403)
    now         = timezone.localtime()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    today_qs  = QueueStatus.objects.filter(station=s, timestamp__gte=today_start)
    month_qs  = QueueStatus.objects.filter(station=s, timestamp__gte=month_start)
    # Sales analytics are disabled until the app can record real transactions.
    # today_txn = FuelTransaction.objects.filter(station=s, timestamp__gte=today_start)
    # month_txn = FuelTransaction.objects.filter(station=s, timestamp__gte=month_start)
    hourly = []
    for hour in range(24):
        h_start = today_start + timedelta(hours=hour)
        h_end   = h_start + timedelta(hours=1)
        h_qs    = QueueStatus.objects.filter(station=s, timestamp__gte=h_start, timestamp__lt=h_end)
        avg     = (sum(q.vehicle_count for q in h_qs) // h_qs.count()) if h_qs.exists() else 0
        hourly.append({'hour': hour, 'avg_vehicles': avg})
    # fuel_breakdown = {}
    # for t in month_txn:
    #     fuel_breakdown[t.fuel_type] = fuel_breakdown.get(t.fuel_type, 0) + t.liters
    peak_hours = sorted(hourly, key=lambda x: x['avg_vehicles'], reverse=True)[:3]
    return JsonResponse({
        'station': s.name,
        'today': {
            'avg_vehicles': (sum(q.vehicle_count for q in today_qs) // today_qs.count()) if today_qs.exists() else 0,
        },
        'monthly': {
            'queue_readings': month_qs.count(),
        },
        'hourly_congestion': hourly,
        'peak_hours': peak_hours,
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def dashboard_transactions(request, station_id):
    days  = int(request.GET.get('days', 7))
    since = timezone.now() - timedelta(days=days)
    try:
        s = Station.objects.get(id=station_id)
    except Station.DoesNotExist:
        return JsonResponse({'error': 'Not found'}, status=404)
    if not _user_owns_station(request.user, s):
        return JsonResponse({'error': 'Not authorized'}, status=403)
    txns = FuelTransaction.objects.filter(station=s, timestamp__gte=since)
    return JsonResponse({'transactions': [
        {'id': t.id, 'fuel_type': t.fuel_type, 'liters': t.liters,
         'price_per_liter': t.price_per_liter, 'amount': t.amount,
         'vehicle_reg': t.vehicle_reg, 'timestamp': str(t.timestamp)}
        for t in txns
    ], 'count': txns.count()})


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def employees_list(request, station_id):
    try:
        s = Station.objects.get(id=station_id)
    except Station.DoesNotExist:
        return JsonResponse({'error': 'Station not found'}, status=404)

    if not _user_owns_station(request.user, s):
        return JsonResponse({'error': 'Not authorized'}, status=403)

    if request.method == 'GET':
        emps = Employee.objects.filter(station=s)
        return JsonResponse({'employees': [
            {'id': e.id, 'name': e.name, 'phone': e.phone, 'role': e.role,
             'shift': e.shift, 'is_active': e.is_active, 'joined_at': str(e.joined_at)}
            for e in emps
        ]})

    data = request.data
    name = data.get('name', '').strip()
    if not name:
        return JsonResponse({'error': 'Name required'}, status=400)
    emp = Employee.objects.create(
        station=s, name=name,
        phone=data.get('phone', ''),
        role=data.get('role', 'Pump Attendant'),
        shift=data.get('shift', 'MORNING'),
    )
    return JsonResponse({'id': emp.id, 'message': 'Employee added'}, status=201)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def employee_delete(request, station_id, employee_id):
    try:
        s = Station.objects.get(id=station_id)
        emp = Employee.objects.get(id=employee_id, station=s)
    except (Station.DoesNotExist, Employee.DoesNotExist):
        return JsonResponse({'error': 'Not found'}, status=404)

    if not _user_owns_station(request.user, s):
        return JsonResponse({'error': 'Not authorized'}, status=403)

    emp.delete()
    return JsonResponse({'message': 'Deleted'})


@api_view(['GET'])
@permission_classes([AllowAny])
def stations_list_simple(request):
    stations = Station.objects.filter(is_active=True).values('id', 'name', 'address')
    return JsonResponse({'stations': list(stations)}, safe=False)
