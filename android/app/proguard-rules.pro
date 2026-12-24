# Python calls these methods by their name.
-keepclassmembers class com.descargador.ProgressListener { void onProgress(...); }
-keepclassmembers class com.descargador.NoticeListener { void onNotice(...); }

# Unused code is removed, but the rest keeps its names: the errors go to the record that the user can copy.
-dontobfuscate
-keepattributes SourceFile,LineNumberTable
