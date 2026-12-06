; NSIS installer hooks (SPEC-P7.2b), wired in tauri.conf.json -> bundle.windows.nsis.installerHooks.
;
; Uninstall with "Delete the application data" ticked (Tauri's own checkbox, or /DELETEAPPDATA when silent) also runs
; `agentosd wipe --yes`: ~\.agentos, the WebView folders, every keychain entry the app wrote and the code sandbox
; profile. Runs before the files are deleted, so the installed sidecar still exists. Never during an update.

!macro NSIS_HOOK_PREUNINSTALL
  ${If} $DeleteAppDataCheckboxState = 1
  ${AndIf} $UpdateMode <> 1
    ; wipe refuses while the app holds a file in ~\.agentos open: close it first (the template's own check).
    !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
    ${If} ${FileExists} "$INSTDIR\agentosd\agentosd.exe"
      DetailPrint "Deleting ${PRODUCTNAME} data (agentosd wipe)..."
      nsExec::ExecToLog '"$INSTDIR\agentosd\agentosd.exe" wipe --yes'
      Pop $0
      ${If} $0 != 0
        DetailPrint "Some ${PRODUCTNAME} data could not be deleted (exit $0). Run 'agentos wipe' later to finish."
      ${EndIf}
    ${EndIf}
  ${EndIf}
!macroend
