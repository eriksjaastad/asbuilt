"""The product's old name, kept while the rename to Meet Your Code finishes (D-029).

`import asbuilt.teach` and `python -m asbuilt.built` still work: every `asbuilt.<name>` is the
`meet_your_code.<name>` module itself, never a second copy. Importing a module by the old name
first leaves its `__spec__` naming the old name, so `importlib.reload` of it does nothing; this
package goes away in the contract step (#9263).
"""

import importlib
import importlib.abc
import importlib.util
import sys

_NEW = "meet_your_code"


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Find `asbuilt.<name>` as `meet_your_code.<name>`."""

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(__name__ + "."):
            return None
        real = _NEW + fullname[len(__name__) :]
        spec = importlib.util.find_spec(real)
        if spec is None:
            return None
        return importlib.util.spec_from_loader(fullname, self, origin=spec.origin, is_package=spec.submodule_search_locations is not None)

    def create_module(self, spec):
        # The old name is bound to the module object the new name already uses.
        return importlib.import_module(_NEW + spec.name[len(__name__) :])

    def exec_module(self, module):
        """Nothing to run: the module was loaded once, under its new name."""

    def get_code(self, fullname):
        """The new module's code, for `python -m asbuilt.<name>`, which runs it as `__main__`."""
        real = _NEW + fullname[len(__name__) :]
        return importlib.util.find_spec(real).loader.get_code(real)


sys.meta_path.insert(0, _Alias())
