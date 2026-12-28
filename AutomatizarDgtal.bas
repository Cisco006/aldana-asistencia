Attribute VB_Name = "AutomatizarDgtal"
Option Explicit

' Cambiar esta constante cuando se defina el encabezado definitivo.
Private Const ENCABEZADO_DIRECCION As String = "Pendiente"
Private Const TEXTO_DIRECCION As String = "Direccion General tecnica, administrativa y legal"

Public Sub ProcesarDgtal()
    Dim origen As Workbook
    Dim resultado As Workbook
    Dim hojaOrigen As Worksheet
    Dim hoja As Worksheet
    Dim ultimaFila As Long
    Dim pantallaAnterior As Boolean

    pantallaAnterior = Application.ScreenUpdating
    On Error GoTo Fallo
    Set origen = Application.ActiveWorkbook
    If origen Is Nothing Then
        MsgBox "Abre el archivo dgtal.xlsx antes de ejecutar la macro.", vbExclamation
        Exit Sub
    End If

    On Error Resume Next
    Set hojaOrigen = origen.Worksheets("Asistencia biometrico")
    On Error GoTo Fallo
    If hojaOrigen Is Nothing Then
        MsgBox "Activa el archivo original que contiene la hoja Asistencia biometrico.", vbExclamation
        Exit Sub
    End If

    ' Evitar procesar otra estructura o ejecutar de nuevo sobre el resultado.
    If hojaOrigen.Range("B15").Value2 <> "Unidad Organizativa" Or _
       hojaOrigen.Range("C15").Value2 <> "Repartici" & ChrW(243) & "n" Or _
       hojaOrigen.Range("P15").Value2 <> "Fecha" Then
        MsgBox "Los encabezados no coinciden con el archivo original. No se realizaron cambios.", vbExclamation
        Exit Sub
    End If

    Application.ScreenUpdating = False
    hojaOrigen.Copy
    Set resultado = Application.ActiveWorkbook
    Set hoja = resultado.Worksheets(1)

    Paso1EliminarCuadros hoja
    Paso2InsertarDireccion hoja

    ultimaFila = hoja.Cells(hoja.Rows.Count, "B").End(xlUp).Row
    If hoja.Range("B1").Value2 <> "Unidad Organizativa" Or _
       hoja.Range("D1").Value2 <> "Repartici" & ChrW(243) & "n" Or _
       hoja.Range("C2").Value2 <> TEXTO_DIRECCION Or _
       hoja.Cells(ultimaFila, "C").Value2 <> TEXTO_DIRECCION Then
        Err.Raise vbObjectError + 1000, , "La comprobacion del resultado no coincide."
    End If

    Application.ScreenUpdating = pantallaAnterior
    MsgBox "Pasos 1 y 2 completados en un libro nuevo." & vbCrLf & _
           "El encabezado C1 queda como Pendiente." & vbCrLf & _
           "Guarda el resultado con otro nombre, por ejemplo dgtal_procesado.xlsx.", vbInformation
    Exit Sub

Fallo:
    Application.ScreenUpdating = pantallaAnterior
    MsgBox "No se pudo completar el proceso: " & Err.Description & vbCrLf & _
           "El archivo original no fue modificado. Si se creo un libro nuevo, puede estar incompleto.", vbExclamation
End Sub

Private Sub Paso1EliminarCuadros(ByVal hoja As Worksheet)
    ' El encabezado original de la fila 15 queda en la fila 1.
    hoja.Rows("1:14").UnMerge
    hoja.Rows("1:14").Delete
End Sub

Private Sub Paso2InsertarDireccion(ByVal hoja As Worksheet)
    Dim ultimaFila As Long
    ultimaFila = hoja.Cells(hoja.Rows.Count, "B").End(xlUp).Row
    hoja.Columns("C").Insert Shift:=xlToRight, CopyOrigin:=xlFormatFromLeftOrAbove
    hoja.Range("C1").Value2 = ENCABEZADO_DIRECCION
    If ultimaFila >= 2 Then
        hoja.Range("C2:C" & ultimaFila).Value2 = TEXTO_DIRECCION
    End If
    hoja.Columns("C").AutoFit
End Sub
