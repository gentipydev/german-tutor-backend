# More topics: decisions

Each with its reason and what was rejected.

1. **Separate worktrees.** Another session works in the app's checkout on
   `feature/grammar-exercise-polish`, with uncommitted changes. Both repos are
   checked out side by side in `~/tools/more_topics_session/worktrees`, each with a
   copy of its `.env`. Rejected: working in the user's folders.
2. **One migration per phase, written again with every level.** The app's fixtures
   come from `content/snapshot`, and the tests want content and snapshot to agree
   at every commit. So each level's commit has the phase's migration as it is by
   then, under one file name; at the end there are exactly two. Rejected: a
   migration per level (six), and fixtures from a snapshot outside the repo (red
   tests at every commit but the last).
3. **The phone's voice: the machinery stays for now.** On `main` the exercise pages
   (`exercise_page.dart`, `said_sentence.dart`, `read_aloud_switch.dart`,
   `rule_scene_view.dart`) still call `UnitSound.say`; the commit that ends it
   (97635ef) is only on `feature/grammar-exercise-polish`. `lib/course/unit_sound.dart`
   is untouched here, so that the two branches merge without a conflict. The report
   says what to delete after both are merged.
4. **"Noch einmal sagen" when no clip can be played.** The desk leaves out what has
   no clip or one the app can't read, so there is no button for an empty round. A
   clip can still fail when the phone's player opens it; then its sentence is left
   out on the page, and if none is left the page goes back to the tutor before
   anything of it shows. Rejected: loading the clips while the card shows. On iOS
   that sets the sound for the whole app while a new call may start.
