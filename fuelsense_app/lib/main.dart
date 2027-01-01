import 'package:flutter/material.dart';
import 'services/api_service.dart';
import 'screens/welcome_screen.dart';
import 'screens/home_screen.dart';
import 'screens/dashboard_screen.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const FuelSenseApp());
}

class FuelSenseApp extends StatelessWidget {
  const FuelSenseApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'FuelSense',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: const Color(0xFF080808),
        primaryColor: const Color(0xFFD4AF37),
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFFD4AF37),
          onPrimary: Color(0xFF080808),
          secondary: Color(0xFFD4AF37),
          onSecondary: Color(0xFF080808),
          surface: Color(0xFF1D1D1D),
          onSurface: Colors.white,
          error: Color(0xFFEF4444),
        ),
        elevatedButtonTheme: ElevatedButtonThemeData(
          style: ElevatedButton.styleFrom(
            foregroundColor: const Color(0xFF080808),
          ),
        ),
        textButtonTheme: TextButtonThemeData(
          style: TextButton.styleFrom(
            foregroundColor: const Color(0xFFD4AF37),
          ),
        ),
        textSelectionTheme: const TextSelectionThemeData(
          cursorColor: Color(0xFFD4AF37),
          selectionColor: Color(0x66D4AF37),
          selectionHandleColor: Color(0xFFD4AF37),
        ),
        fontFamily: 'SF Pro Display',
        pageTransitionsTheme: const PageTransitionsTheme(builders: {
          TargetPlatform.android: CupertinoPageTransitionsBuilder(),
          TargetPlatform.iOS: CupertinoPageTransitionsBuilder(),
          TargetPlatform.windows: FadeUpwardsPageTransitionsBuilder(),
          TargetPlatform.linux: FadeUpwardsPageTransitionsBuilder(),
        }),
      ),
      home: const SplashGate(),
    );
  }
}

class SplashGate extends StatefulWidget {
  const SplashGate({super.key});
  @override
  State<SplashGate> createState() => _SplashGateState();
}

class _SplashGateState extends State<SplashGate> with SingleTickerProviderStateMixin {
  late AnimationController _ctrl;
  late Animation<double> _fade;
  late Animation<double> _scale;

  @override
  void initState() {
    super.initState();
    _ctrl = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));
    _fade = Tween<double>(begin: 0, end: 1).animate(CurvedAnimation(parent: _ctrl, curve: const Interval(0.0, 0.6, curve: Curves.easeOut)));
    _scale = Tween<double>(begin: 0.7, end: 1.0).animate(CurvedAnimation(parent: _ctrl, curve: const Interval(0.0, 0.7, curve: Curves.elasticOut)));
    _ctrl.forward();
    _route();
  }

  Future<void> _route() async {
    await Future.delayed(const Duration(milliseconds: 2000));
    if (!mounted) return;
    Widget target = const WelcomeScreen();
    try {
      final loggedIn = await ApiService.isLoggedIn();
      if (loggedIn) {
        final user = await ApiService.getSavedUser();
        final isOwner = user?['is_station_owner'] == true;
        final stationId = user?['owned_station_id'];
        target = (isOwner && stationId != null)
            ? DashboardScreen(stationId: stationId)
            : const HomeScreen();
      }
    } catch (_) {
      // Unreadable saved login: start from the Welcome screen instead of
      // staying on the splash screen.
      target = const WelcomeScreen();
    }
    if (!mounted) return;
    Navigator.pushReplacement(context, PageRouteBuilder(
      transitionDuration: const Duration(milliseconds: 600),
      pageBuilder: (_, __, ___) => target,
      transitionsBuilder: (_, anim, __, child) => FadeTransition(opacity: anim, child: child),
    ));
  }

  @override
  void dispose() { _ctrl.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF080808),
      body: Stack(children: [
        CustomPaint(size: MediaQuery.of(context).size, painter: _GridPainter()),
        Positioned(top: -120, left: -80, child: _glowOrb(300, const Color(0xFFD4AF37).withOpacity(0.12))),
        Positioned(bottom: -80, right: -60, child: _glowOrb(250, const Color(0xFFD4AF37).withOpacity(0.06))),
        Center(child: AnimatedBuilder(
          animation: _ctrl,
          builder: (_, __) => FadeTransition(
            opacity: _fade,
            child: ScaleTransition(
              scale: _scale,
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                Container(
                  width: 100, height: 100,
                  decoration: BoxDecoration(
                    color: const Color(0xFFD4AF37).withOpacity(0.15),
                    borderRadius: BorderRadius.circular(28),
                    border: Border.all(color: const Color(0xFFD4AF37).withOpacity(0.3), width: 1.5),
                  ),
                  child: const Icon(Icons.local_gas_station_rounded, color: Color(0xFFD4AF37), size: 52),
                ),
                const SizedBox(height: 24),
                const Text('FUELSENSE', style: TextStyle(
                  color: Colors.white,
                  fontSize: 28,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 6,
                )),
                const SizedBox(height: 8),
                Text('Smart Fuel Intelligence', style: TextStyle(
                  color: Colors.white.withOpacity(0.65),
                  fontSize: 13,
                  letterSpacing: 2,
                )),
                const SizedBox(height: 48),
                SizedBox(
                  width: 24, height: 24,
                  child: CircularProgressIndicator(
                    strokeWidth: 2,
                    valueColor: AlwaysStoppedAnimation<Color>(const Color(0xFFD4AF37).withOpacity(0.6)),
                  ),
                ),
              ]),
            ),
          ),
        )),
      ]),
    );
  }

  Widget _glowOrb(double size, Color color) => Container(
    width: size, height: size,
    decoration: BoxDecoration(shape: BoxShape.circle, color: color),
  );
}

class _GridPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()..color = Colors.white.withOpacity(0.025)..strokeWidth = 0.5;
    for (double x = 0; x < size.width; x += 50) canvas.drawLine(Offset(x, 0), Offset(x, size.height), p);
    for (double y = 0; y < size.height; y += 50) canvas.drawLine(Offset(0, y), Offset(size.width, y), p);
  }
  @override bool shouldRepaint(_) => false;
}