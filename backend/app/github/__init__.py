"""The Panel's GitHub app (DM-235): the Panel reads the repositories of its
projects through its own app on GitHub, read only.

- ``app.github.app`` -- the app itself: its key signs a JWT, the JWT finds the
  installation of a repository and gets a pass (an installation token) for
  that one repository, ``contents: read``; the pass lives in the process'
  memory alone and no longer than GitHub gives it.
- ``app.github.lists`` -- which repositories a project may read: its own
  (``projects.repo``) always, and those its list (``project_repos``) holds;
  only the Panel's owner changes the list.

The app is the option ``github`` of the Panel's passport: off (the option not
in the passport), the Panel reads GitHub as before -- with no key. Neither
the app's key, nor a JWT, nor a pass ever leaves the process: no answer of
the API, no line of the audit or of the logs, no text for an AI carries one.
"""
