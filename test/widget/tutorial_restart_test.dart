import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:sudaku/SudokuScreen.dart';
import 'package:sudaku/TrophyRoom.dart';

import 'tutorial_test.dart' show getTestTheme;

/// A 9x9 puzzle with plenty of empty cells - the tutorial can run on it.
const String _openPuzzle =
    '4...3.......6..8..........1....5..9..8....6...7.2........1.27..5.3....4.9........';

/// A solved 9x9 grid - no empty cells for the tutorial to teach on.
const String _solvedPuzzle =
    '534678912'
    '672195348'
    '198342567'
    '859761423'
    '426853791'
    '713924856'
    '961537284'
    '287419635'
    '345286179';

List<int> _parse(String s) =>
    s.split('').map((c) => c == '.' ? 0 : int.parse(c)).toList();

Widget _createApp(List<int> puzzle) {
  return MaterialApp(
    theme: ThemeData.light(),
    home: Builder(
      builder: (ctx) => Scaffold(
        body: Center(
          child: ElevatedButton(
            child: const Text('OPEN'),
            onPressed: () => Navigator.of(ctx).pushNamed(
              SudokuScreen.routeName,
              arguments: SudokuScreenArguments(
                n: 3,
                isDemoMode: true,
                demoPuzzle: puzzle,
              ),
            ),
          ),
        ),
      ),
    ),
    routes: {
      SudokuScreen.routeName: (ctx) =>
          SudokuScreen(sudokuThemeFunc: getTestTheme),
    },
  );
}

Future<void> _settle(WidgetTester tester) async {
  for (int i = 0; i < 5; i++) {
    await tester.pump(const Duration(milliseconds: 400));
  }
}

/// Opens the puzzle screen and gets rid of the automatic tutorial offer, so
/// each test starts from the state a returning player sees.
Future<void> _openPuzzleScreen(WidgetTester tester, List<int> puzzle) async {
  await tester.pumpWidget(_createApp(puzzle));
  await _settle(tester);
  await tester.tap(find.text('OPEN'));
  await _settle(tester);

  if (find.text('Start Tutorial').evaluate().isNotEmpty) {
    await tester.tap(find.text('Skip'));
    await _settle(tester);
  }
}

Future<void> _tapTutorialMenuEntry(WidgetTester tester) async {
  await tester.tap(find.byIcon(Icons.more_vert_rounded));
  await _settle(tester);
  await tester.tap(find.text('Tutorial'));
  await _settle(tester);
}

void main() {
  group('Restarting the tutorial from the toolbar menu', () {
    setUp(() {
      SharedPreferences.setMockInitialValues({});
    });

    testWidgets('offers the tutorial again after it has been completed',
        (WidgetTester tester) async {
      // The player already earned "Quick Learner"; the menu entry has to keep
      // working for them, otherwise the tutorial is gone for good.
      await TrophyRoomStorage.markTutorialCompleted();
      expect(
        await TrophyRoomStorage.isAchievementUnlocked(
            AchievementType.tutorialComplete),
        isTrue,
      );

      await _openPuzzleScreen(tester, _parse(_openPuzzle));
      await _tapTutorialMenuEntry(tester);

      expect(find.text('Start Tutorial'), findsOneWidget);
    });

    testWidgets('starts the lesson when the offer is accepted',
        (WidgetTester tester) async {
      await TrophyRoomStorage.markTutorialCompleted();

      await _openPuzzleScreen(tester, _parse(_openPuzzle));
      await _tapTutorialMenuEntry(tester);
      await tester.tap(find.text('Start Tutorial'));
      await _settle(tester);

      // First page of the stage 0 concept introduction.
      expect(find.text('What is a Constraint?'), findsOneWidget);
    });

    testWidgets('explains itself instead of doing nothing on a solved puzzle',
        (WidgetTester tester) async {
      await _openPuzzleScreen(tester, _parse(_solvedPuzzle));
      await _tapTutorialMenuEntry(tester);

      expect(find.text('Start Tutorial'), findsNothing);
      expect(
        find.textContaining('at least two empty'),
        findsOneWidget,
        reason: 'the menu entry must say why the tutorial cannot run',
      );
    });
  });
}
