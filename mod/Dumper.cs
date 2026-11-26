using System;
using System.Reflection;
using System.Text;
using Il2CppInterop.Runtime;
using Il2CppInterop.Runtime.InteropTypes.Arrays;
using SI.Core;
using SI.Interop;
using IlBindingFlags = Il2CppSystem.Reflection.BindingFlags;

namespace FMMentoringMod;

/// <summary>
/// Prints game objects as text. Game references (team, player, mentoring group) are printed
/// as their id pairs; anything else is walked with the game's own reflection.
/// </summary>
internal static class Dumper
{
    private const int MaxChars = 12000;
    private const int MaxItems = 40;

    private static readonly IlBindingFlags InstanceFields =
        IlBindingFlags.Instance | IlBindingFlags.Public | IlBindingFlags.NonPublic | IlBindingFlags.DeclaredOnly;

    private static readonly MethodInfo ArrayGetValue =
        typeof(Il2CppSystem.Array).GetMethod("GetValue", new[] { typeof(int) });

    /// <summary>"TeamTrainingReference(123:4, 456:7)": each pair is (id kind : value).</summary>
    public static void Reference(InteropReference r, StringBuilder sb)
    {
        if (r == null)
        {
            sb.Append("null");
            return;
        }
        sb.Append(TypeName(r)).Append('(');
        try
        {
            var ids = r.m_id;
            if (ids != null)
            {
                for (var i = 0; i < ids.Count; i++)
                {
                    var p = ids[i];
                    if (i > 0) sb.Append(", ");
                    sb.Append(p.m_id).Append(':').Append(p.m_value);
                }
            }
        }
        catch (Exception e)
        {
            sb.Append('<').Append(e.GetType().Name).Append('>');
        }
        sb.Append(')');
    }

    /// <summary>A TypedValue: its kind, the game's own text for it, and what it holds.</summary>
    public static void Value(TypedValue v, int depth, StringBuilder sb)
    {
        if (v == null)
        {
            sb.Append("null");
            return;
        }
        sb.Append(TypeName(v));
        try
        {
            sb.Append(" \"").Append(v.AsString()).Append('"');
        }
        catch
        {
            // Not every value has a text form.
        }
        try
        {
            var inner = v.Get();
            if (inner == null) return;
            var innerType = TypeName(inner);
            if (innerType == "NullReference") return;
            sb.Append(" -> ");
            Il2Cpp(inner, depth - 1, sb);
        }
        catch (Exception e)
        {
            sb.Append(" <").Append(e.GetType().Name).Append('>');
        }
    }

    public static void Any(object o, int depth, StringBuilder sb)
    {
        switch (o)
        {
            case null:
                sb.Append("null");
                return;
            case Il2CppSystem.Object il:
                Il2Cpp(il, depth, sb);
                return;
            case string s:
                sb.Append('"').Append(s).Append('"');
                return;
        }

        var t = o.GetType();
        if (t.IsPrimitive || t.IsEnum)
        {
            sb.Append(o);
            return;
        }
        if (t.IsValueType)
        {
            sb.Append(t.Name).Append(" { ");
            var first = true;
            foreach (var f in t.GetFields(System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public |
                                          System.Reflection.BindingFlags.NonPublic))
            {
                if (!first) sb.Append(", ");
                first = false;
                sb.Append(f.Name).Append('=');
                try
                {
                    Any(f.GetValue(o), depth - 1, sb);
                }
                catch (Exception e)
                {
                    sb.Append('<').Append(e.GetType().Name).Append('>');
                }
            }
            sb.Append(" }");
            return;
        }
        sb.Append(Safe(o));
    }

    public static void Il2Cpp(Il2CppSystem.Object o, int depth, StringBuilder sb)
    {
        if (o == null)
        {
            sb.Append("null");
            return;
        }
        if (sb.Length > MaxChars)
        {
            sb.Append("...");
            return;
        }

        var asRef = o.TryCast<InteropReference>();
        if (asRef != null)
        {
            Reference(asRef, sb);
            return;
        }
        var asValue = o.TryCast<TypedValue>();
        if (asValue != null)
        {
            Value(asValue, depth, sb);
            return;
        }

        Il2CppSystem.Type type;
        try
        {
            type = o.GetIl2CppType();
        }
        catch
        {
            sb.Append(Safe(o));
            return;
        }

        var typeName = Safe(() => type.FullName) ?? Safe(() => type.Name) ?? "?";
        var primitive = Primitive(o, typeName);
        if (primitive != null)
        {
            sb.Append(primitive);
            return;
        }
        if (depth <= 0)
        {
            sb.Append('<').Append(Short(typeName)).Append('>');
            return;
        }
        if (type.IsArray)
        {
            DumpArray(o, type, typeName, depth, sb);
            return;
        }

        sb.Append(Short(typeName)).Append(" { ");
        var first = true;
        for (var cur = type; cur != null; cur = cur.BaseType)
        {
            var curName = Safe(() => cur.FullName) ?? "";
            if (curName is "System.Object" or "System.ValueType" or "System.Enum" or "UnityEngine.Object") break;

            Il2CppReferenceArray<Il2CppSystem.Reflection.FieldInfo> fields;
            try
            {
                fields = cur.GetFields(InstanceFields);
            }
            catch
            {
                break;
            }

            foreach (var f in fields)
            {
                if (!first) sb.Append(", ");
                first = false;
                sb.Append(f.Name).Append('=');
                try
                {
                    Il2Cpp(f.GetValue(o), depth - 1, sb);
                }
                catch (Exception e)
                {
                    sb.Append('<').Append(e.GetType().Name).Append('>');
                }
                if (sb.Length > MaxChars) break;
            }
        }
        sb.Append(" }");
    }

    /// <summary>Unboxes numbers, bools and strings. Il2Cpp boxes don't print their value via ToString.</summary>
    private static string Primitive(Il2CppSystem.Object o, string typeName)
    {
        try
        {
            return typeName switch
            {
                "System.Int32" => o.Unbox<int>().ToString(),
                "System.UInt32" => o.Unbox<uint>().ToString(),
                "System.Int64" => o.Unbox<long>().ToString(),
                "System.UInt64" => o.Unbox<ulong>().ToString(),
                "System.Int16" => o.Unbox<short>().ToString(),
                "System.UInt16" => o.Unbox<ushort>().ToString(),
                "System.Byte" => o.Unbox<byte>().ToString(),
                "System.SByte" => o.Unbox<sbyte>().ToString(),
                "System.Boolean" => o.Unbox<bool>() ? "true" : "false",
                "System.Single" => o.Unbox<float>().ToString("R"),
                "System.Double" => o.Unbox<double>().ToString("R"),
                "System.Char" => "'" + o.Unbox<char>() + "'",
                "System.String" => "\"" + IL2CPP.Il2CppStringToManaged(o.Pointer) + "\"",
                _ => null,
            };
        }
        catch
        {
            return null;
        }
    }

    private static void DumpArray(Il2CppSystem.Object o, Il2CppSystem.Type type, string typeName, int depth, StringBuilder sb)
    {
        var element = type.GetElementType();
        var elementIsValue = element != null && element.IsValueType;
        sb.Append(Short(typeName));

        if (!elementIsValue)
        {
            var arr = new Il2CppReferenceArray<Il2CppSystem.Object>(o.Pointer);
            var n = arr.Length;
            sb.Append(" len=").Append(n).Append(" [");
            var shown = 0;
            for (var i = 0; i < n && shown < MaxItems; i++)
            {
                var item = arr[i];
                if (item == null) continue; // list backing arrays are padded with nulls
                if (shown++ > 0) sb.Append(", ");
                sb.Append('#').Append(i).Append(' ');
                Il2Cpp(item, depth - 1, sb);
            }
            sb.Append(']');
            return;
        }

        if (ArrayGetValue == null)
        {
            sb.Append(" (struct array)");
            return;
        }
        var array = o.Cast<Il2CppSystem.Array>();
        var length = array.Length;
        sb.Append(" len=").Append(length).Append(" [");
        for (var i = 0; i < length && i < MaxItems; i++)
        {
            if (i > 0) sb.Append(", ");
            try
            {
                Il2Cpp((Il2CppSystem.Object)ArrayGetValue.Invoke(array, new object[] { i }), depth - 1, sb);
            }
            catch (Exception e)
            {
                sb.Append('<').Append(e.GetType().Name).Append('>');
            }
        }
        sb.Append(']');
    }

    public static string TypeName(Il2CppSystem.Object o)
    {
        try
        {
            return o.GetIl2CppType().Name;
        }
        catch
        {
            return o.GetType().Name;
        }
    }

    private static string Short(string typeName)
    {
        var cut = typeName.IndexOf(", Version=", StringComparison.Ordinal);
        return cut > 0 ? typeName.Substring(0, cut) + "...]]" : typeName;
    }

    private static string Safe(object o)
    {
        try
        {
            return o.ToString();
        }
        catch
        {
            return "?";
        }
    }

    private static string Safe(Func<string> f)
    {
        try
        {
            return f();
        }
        catch
        {
            return null;
        }
    }
}
