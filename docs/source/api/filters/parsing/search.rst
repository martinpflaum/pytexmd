Indexed command search
======================

The content pass uses one search plan per document and a fresh cursor for
each text fragment. The cursor chooses a rule. The rule's existing
``split_and_create`` method still reads arguments and nested environments.

* Register literal commands only when their positions follow
  ``splitting.position_of`` with safe splitting enabled.
* Cache a rule's next position only if removing a prefix cannot change
  the match in the retained suffix. Keep lookbehind and math-aware rules
  on the default search path.
* When rules match at the same offset, the last registered rule wins.
  Rewriting the remaining text invalidates cached offsets.

.. automodule:: pytexmd.filter.search
   :members:
