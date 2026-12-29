"""The Android app on a real phone, with a stand-in for the recogniser.

    cd android && ./gradlew installCheck installCheckAndroidTest
    KHATT_DEVICE=<phone> uv run pytest tests/android/app

They run in an app of their own, "Murmurink check", and delete only its data. Camera, photos and "save as" are played by the
tests, so no picture and no file of the phone's owner is touched. The phone must be unlocked and left alone meanwhile.
Each test of AppTest.kt runs in a process of its own, because Android ends the app when a permission is taken away, and
because some tests ask what is left after the app was killed.
"""
import os

import pytest
from conftest import put_backup, run


@pytest.mark.parametrize("test", ["asksForMicrophoneAtFirstPress", "explainsWhenRefused"])
def test_permission(fresh, test):
    run(f"AppTest#{test}")


@pytest.mark.parametrize("test", ["turningThePhoneKeepsTheRecording", "leavingStopsTheMicrophoneAndKeepsTheWords",
                                  "losingTheSoundStopsTheMicrophone", "musicGoesOnWhenThePageDiesWhileSomebodySpeaks"])
def test_speaking(allowed, test):
    run(f"AppTest#{test}")


@pytest.mark.parametrize("test", ["learningKeepsTheScreenOnAndSurvivesHome", "cancelledLearningKeepsThePhotoForAnotherTry"])
def test_learning(fresh, test):
    run(f"AppTest#{test}")


@pytest.mark.parametrize("test", ["backClosesTheMenuBeforeLeaving", "theKeyboardHidesNoLine", "nothingLiesUnderTheBars",
                                  "thePageComesBackAfterItsProcessDied", "hasNoWayOut", "linksOpenOutside"])
def test_screen(fresh, test):
    run(f"AppTest#{test}")


@pytest.mark.skipif("KHATT_MAY_COPY" not in os.environ, reason="replaces what the phone's owner has copied: ask, then set KHATT_MAY_COPY")
def test_copy(fresh):
    run("AppTest#copies")


def test_text_and_handwriting_survive_the_end_of_the_process(fresh, tmp_path):
    put_backup(tmp_path)
    run("AppTest#writesWithHandwriting")  # `am instrument` kills the app at its end
    run("AppTest#hasTheHandwritingAgain")


def test_text_survives_a_crash(fresh):
    run("AppTest#writesAndIsKilledAtOnce")
    run("AppTest#hasTheTextAgain")


@pytest.mark.parametrize("test", ["choosesPhotos", "shrinksLargePhotoAndDeletesItsCopy", "choosingNothingCanBeRepeated", "takesPhoto",
                                  "savesThePictureWhereTheUserWants", "savingCanBeCancelled",
                                  "secondSaveIsRefusedAndTheFirstGoesOn"])
def test_files(fresh, test):
    run(f"AppTest#{test}")
