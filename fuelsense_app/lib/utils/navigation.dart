import 'package:flutter/material.dart';

import '../screens/welcome_screen.dart';

/// Goes back one screen. If there is no screen to go back to (for example the
/// screen was opened as the first screen of the app), it opens the Welcome
/// screen instead of popping the only route, which would leave a blank screen.
void goBackOrWelcome(BuildContext context) {
  if (Navigator.canPop(context)) {
    Navigator.pop(context);
  } else {
    Navigator.pushReplacement(
      context,
      MaterialPageRoute(builder: (_) => const WelcomeScreen()),
    );
  }
}
