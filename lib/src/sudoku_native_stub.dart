/// Web stand-in for the native sudoku solver.
///
/// dart:ffi does not exist on the web, so the Algorithm X library cannot be
/// loaded there. Rather than branch at every call site, this stub answers the
/// way a failed native call already does: puzzles come from the bundled files
/// (assets/top1465, top44) and difficulty is simply unknown.
///
/// Compiling the C to wasm would give the web build the real thing; until then
/// this keeps the app honest about what it does not know.
class SudokuNative {
  /// Whether the native solver is actually behind this API.
  static const bool isSupported = false;

  /// Always null on the web: callers fall back to the bundled puzzle files.
  static List<int>? generate({
    required int n,
    int seed = 0,
    double difficulty = 1.0,
    int timeoutMs = 5000,
    bool trivialAllowed = true,
  }) =>
      null;

  /// Not available on the web. Nothing in the app calls this directly - it
  /// backs difficulty estimation, which returns null here instead.
  static int solve(List<int> table, int n) => throw UnsupportedError(
      'The native solver is unavailable on the web build.');

  /// Always null on the web, so difficulty is reported as unknown.
  static Map<String, int>? estimateDifficulty(List<int> table, int n,
          {int numSamples = 25}) =>
      null;
}
