#!/usr/bin/env python3
# vim:sw=8:ts=8:et:nowrap

import optparse
import os
import re
import shutil
import sys
import tempfile

import miscfuncs

# change current directory to pyscraper folder script is in
os.chdir(os.path.dirname(sys.argv[0]) or ".")

from resolvemembernames import memberList

toppath = miscfuncs.toppath


# File names of patch files
def GenPatchFileNames(typ, fin, filename=None):
    # transform the typ in case
    if typ == "lords":
        typ = "lordspages"

    pdire = os.path.join(toppath, "patches", typ)
    if not os.path.isdir(pdire):
        os.mkdir(pdire)

    fin = os.path.basename(fin)
    patchfile = os.path.join(pdire, "%s.patch" % fin)
    tmpfile = tempfile.mktemp(prefix="patchtmp-%s-" % fin, dir=miscfuncs.tmppath)
    tmppatchfile = os.path.join(pdire, "%s.patch.new" % fin)

    return patchfile, tmpfile, tmppatchfile


# Launches editor on copy of file, and makes patch file of changes the user
# makes interactively
def RunPatchToolW(typ, fin, stamp, frag, fpatch=None):
    if fpatch is None:
        fpatch = fin
    (patchfile, tmpfile, tmppatchfile) = GenPatchFileNames(typ, fpatch)

    shutil.copyfile(fin, tmpfile)
    if os.path.isfile(patchfile):
        print("Patching ", patchfile)
        status = os.system('patch --quiet "%s" < "%s"' % (tmpfile, patchfile))

    # run the editor (first finding the line number to be edited)
    gp = 0
    finforlines = open(tmpfile, "r")
    rforlines = finforlines.read()
    finforlines.close()

    if type(stamp) is str:
        ganamef = re.search(("(?i)%s" % stamp), rforlines)
        if ganamef:
            gp = ganamef.start()
    elif stamp:
        aname = stamp.GetAName()
        ganamef = re.search(
            ('(?i)<a name\s*=\s*"%s">([\s\S]*?)<a name' % aname), rforlines
        )
        if ganamef:
            gp = ganamef.start(1)
    else:
        ganamef = None

    if not frag:
        fragl = -1
    elif ganamef:
        fragl = ganamef.group(1).find(str(frag))
    else:
        fragl = rforlines.find(str(frag))
    if fragl != -1:
        gp += fragl

    gl = rforlines.count("\n", 0, gp)
    gc = 0
    if gl:
        gc = gp - rforlines.rfind("\n", 0, gp)
    # print "find loc codes ", gp, gl, gc

    if 1 == 0 and sys.platform == "win32":
        os.system(
            '"C:\Program Files\ConTEXT\ConTEXT" %s /g%d:%d' % (tmpfile, gc + 1, gl + 1)
        )
    else:
        # TODO add column support using gc + 1, if you can work out vim's syntax
        editor = os.getenv("EDITOR")
        if not editor:
            editor = "vim"
        os.system('%s "%s" +%d' % (editor, tmpfile, gl + 1))

    # now create the diff file
    if os.path.isfile(tmppatchfile):
        os.remove(tmppatchfile)
    ern = os.system('diff -u "%s" "%s" > "%s"' % (fin, tmpfile, tmppatchfile))
    if ern == 2:
        print("Error running diff")
        sys.exit(1)
    os.remove(tmpfile)
    if os.path.isfile(patchfile):
        os.remove(patchfile)
    if os.path.getsize(tmppatchfile):
        os.rename(tmppatchfile, patchfile)
        print("Making patchfile ", patchfile)


def RunPatchTool(typ, fin, ce, fpatch=None):
    if not ce.stamp:
        print("No stamp available, so won't move your cursor to right place")

    print("\nHit RETURN to launch your editor to make patches ")
    sys.stdin.readline()
    RunPatchToolW(typ, fin, ce.stamp, ce.fragment, fpatch)
    memberList.reloadJSON()


# So it works from the command line
if __name__ == "__main__":
    parser = optparse.OptionParser()

    (options, args) = parser.parse_args()

    args = [sys.argv[0]] + args
    # print args

    if len(args) != 3:
        print("""
This generates files for the patchfilter.py filter.

They are standard patch files which apply to the glued HTML files which we
download from Hansard.  Any special errors in Hansard are fixed by
these patches.

Run this tool like this:
  ./patchtool.py wrans 2004-03-25

This will launch your editor, and upon exit write out a patch of your changes
in the patches folder underneath this folder.  The original file is
untouched.  We consider the patches permanent data, so add them to CVS.
""")
        sys.exit(1)
    RunPatchToolW(args[1], args[2], None, "")
