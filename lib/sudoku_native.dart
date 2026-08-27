/// Entry point for the native sudoku solver.
///
/// The implementation is chosen at compile time: every platform with dart:io
/// gets the dart:ffi binding, and the web build gets a stub. Both expose the
/// same `SudokuNative` API, so callers never branch on platform - they handle
/// the null returns they already had to handle when generation failed.
///
/// See doc/solver.md.
export 'src/sudoku_native_stub.dart'
    if (dart.library.io) 'src/sudoku_native_ffi.dart';
