# SPDX-FileCopyrightText: Copyright (c) 2024 NVIDIA CORPORATION & AFFILIATES.
# All rights reserved.
# SPDX-License-Identifier: LicenseRef-NvidiaProprietary
#
# NVIDIA CORPORATION, its affiliates and licensors retain all intellectual
# property and proprietary rights in and to this material, related
# documentation and any modifications thereto. Any use, reproduction,
# disclosure or distribution of this material and related documentation
# without an express license agreement from NVIDIA CORPORATION or
# its affiliates is strictly prohibited.

import omni.ext
import omni.usd
import omni.ui as ui
from pxr import Usd, UsdGeom, Sdf, Gf
import omni.kit.commands


# Functions and vars are available to other extensions as usual in python:
# `normal_expansion.python_ui_extension.some_public_function(x)`
def some_public_function(x: int):
    """This is a public function that can be called from other extensions."""
    print(f"[normal_expansion.python_ui_extension] some_public_function was called with {x}")
    return x**x


# Any class derived from `omni.ext.IExt` in the top level module (defined in
# `python.modules` of `extension.toml`) will be instantiated when the extension
# gets enabled, and `on_startup(ext_id)` will be called. Later when the
# extension gets disabled on_shutdown() is called.
class NormalExpansionExtension(omni.ext.IExt):
    """Extension to create expanded geometry along normal direction."""

    def on_startup(self, _ext_id):
        """This is called every time the extension is activated."""
        print("[normal_expansion.python_ui_extension] Extension startup")

        # Initialize expansion amount
        self._expansion_amount = 100.0
        # Initialize expansion direction: True = outward (向外), False = inward (向内)
        self._expand_outward = True

        # Create UI window with button
        self._window = ui.Window("Normal Expansion Tool", width=320, height=300)
        with self._window.frame:
            with ui.VStack(spacing=5):
                ui.Label("Create Expanded Geometry", style={"font_size": 14})
                ui.Spacer(height=5)

                ui.Label(
                    "Select a mesh or Xform object and click the button.\nIf Xform is selected, all meshes inside will be processed.",
                    word_wrap=True
                )
                ui.Spacer(height=10)

                with ui.HStack():
                    ui.Label("Expand Units:", width=120)
                    self._expansion_field = ui.FloatField(
                        model=ui.SimpleFloatModel(self._expansion_amount),
                        width=100
                    )
                    self._expansion_field.model.add_value_changed_fn(self._on_expansion_changed)

                ui.Spacer(height=5)

                with ui.HStack():
                    ui.Label("Direction:", width=120)
                    self._direction_combo = ui.ComboBox(0, "Outward", "Inward", width=100)

                ui.Spacer(height=10)

                ui.Button(
                    "Create Expanded Object",
                    clicked_fn=self._on_create_expanded_object,
                    height=40,
                    style={"font_size": 14}
                )

                ui.Spacer(height=5)

                self._status_label = ui.Label("Ready", style={"color": 0xFFCCCCCC})

    def on_shutdown(self):
        """This is called every time the extension is deactivated. It is used
        to clean up the extension state."""
        print("[normal_expansion.python_ui_extension] Extension shutdown")
        if hasattr(self, '_window'):
            self._window = None

    def _on_expansion_changed(self, model):
        """Handle expansion amount value change."""
        if model:
            self._expansion_amount = model.get_value_as_float()

    def _get_direction(self):
        """Get current direction from ComboBox."""
        try:
            selected_index = int(self._direction_combo.model.get_item_value_model().get_value_as_int())
            return (selected_index == 0)  # 0 = Outward, 1 = Inward
        except Exception:
            return True  # Default to outward

    def _collect_meshes_from_prim(self, prim):
        """Recursively collect all mesh prims from a prim and its children."""
        meshes = []

        if not prim or not prim.IsValid():
            return meshes

        # If it's a mesh, add it to the list
        if prim.IsA(UsdGeom.Mesh):
            meshes.append(prim)

        # Recursively process children
        for child in prim.GetChildren():
            meshes.extend(self._collect_meshes_from_prim(child))

        return meshes

    def _create_container_xform(self, stage, parent_path, source_prim):
        """Create a container Xform to hold all expanded meshes."""
        try:
            # Generate unique name for container Xform
            base_name = source_prim.GetName()
            container_name = f"{base_name}_Expanded_Container"
            container_path = parent_path.AppendChild(container_name)

            # Ensure path is unique
            counter = 1
            while stage.GetPrimAtPath(container_path).IsValid():
                container_name = f"{base_name}_Expanded_Container_{counter:02d}"
                container_path = parent_path.AppendChild(container_name)
                counter += 1

            # Create the container Xform
            container_xform = UsdGeom.Xform.Define(stage, container_path)
            print(f"[normal_expansion.python_ui_extension] Created container Xform: {container_path}")
            return container_path

        except Exception as e:
            print(f"[normal_expansion.python_ui_extension] Error creating container Xform: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _process_single_mesh(self, stage, prim, container_xform_path):
        """Process a single mesh to create expanded geometry."""
        try:
            # Read mesh data
            mesh = UsdGeom.Mesh(prim)
            points_attr = mesh.GetPointsAttr()
            normals_attr = mesh.GetNormalsAttr()

            if not points_attr:
                print(f"[normal_expansion.python_ui_extension] Mesh has no points: {prim.GetPath()}")
                return None

            points = points_attr.Get()
            if not points or len(points) == 0:
                print(f"[normal_expansion.python_ui_extension] Mesh has empty points: {prim.GetPath()}")
                return None

            # Get normals (if available)
            normals = None
            normals_interpolation = None
            if normals_attr:
                normals = normals_attr.Get()
                normals_interpolation = mesh.GetNormalsInterpolation()
                print(f"[normal_expansion.python_ui_extension] Normals interpolation: {normals_interpolation}, count: {len(normals) if normals else 0}")

            # Get current direction from ComboBox
            self._expand_outward = self._get_direction()

            # Expand points along normals only (to avoid distortion)
            expansion_amount = self._expansion_amount
            expanded_points = self._expand_points_along_normals(
                points, normals, expansion_amount, normals_interpolation, mesh
            )

            # Create new mesh with expanded geometry in the container Xform
            new_prim_path = self._create_expanded_mesh(stage, prim, expanded_points, mesh, container_xform_path)
            return new_prim_path

        except Exception as e:
            print(f"[normal_expansion.python_ui_extension] Error processing mesh {prim.GetPath()}: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _on_create_expanded_object(self):
        """Handle button click to create expanded object along normals."""
        try:
            # Get USD context and selection
            usd_context = omni.usd.get_context()
            stage = usd_context.get_stage()

            if not stage:
                self._status_label.text = "Error: No USD stage found"
                print("[normal_expansion.python_ui_extension] No USD stage found")
                return

            selection = usd_context.get_selection().get_selected_prim_paths()

            if not selection:
                self._status_label.text = "Error: No object selected"
                print("[normal_expansion.python_ui_extension] No prims selected")
                return

            # Process first selected prim
            prim_path = selection[0]
            prim = stage.GetPrimAtPath(prim_path)

            if not prim or not prim.IsValid():
                self._status_label.text = f"Error: Invalid prim at {prim_path}"
                print(f"[normal_expansion.python_ui_extension] Invalid prim: {prim_path}")
                return

            # Collect meshes to process
            meshes_to_process = []
            parent_xform_path = None

            if prim.IsA(UsdGeom.Mesh):
                # If it's a mesh, process it directly
                meshes_to_process = [prim]
                # Use mesh's parent as the parent for new Xform
                parent_xform_path = prim.GetPath().GetParentPath()
            elif prim.IsA(UsdGeom.Xformable):
                # If it's an Xform, collect all meshes inside it
                meshes_to_process = self._collect_meshes_from_prim(prim)
                if not meshes_to_process:
                    self._status_label.text = "Error: No meshes found in selected Xform"
                    print(f"[normal_expansion.python_ui_extension] No meshes found in Xform: {prim_path}")
                    return
                # Use the selected Xform as the parent for new Xform
                parent_xform_path = prim.GetPath()
            else:
                self._status_label.text = "Error: Selected object is not a mesh or Xform"
                print(f"[normal_expansion.python_ui_extension] Prim is not a mesh or Xform: {prim_path}")
                return

            # Create a new Xform to contain all expanded meshes
            container_xform_path = self._create_container_xform(stage, parent_xform_path, prim)
            if not container_xform_path:
                self._status_label.text = "Error: Failed to create container Xform"
                print(f"[normal_expansion.python_ui_extension] Failed to create container Xform")
                return

            # Process all collected meshes
            success_count = 0
            failed_count = 0
            created_paths = []

            for mesh_prim in meshes_to_process:
                new_path = self._process_single_mesh(stage, mesh_prim, container_xform_path)
                if new_path:
                    success_count += 1
                    created_paths.append(new_path)
                    print(f"[normal_expansion.python_ui_extension] Created expanded mesh: {new_path}")
                else:
                    failed_count += 1

            # Update status message
            if success_count > 0:
                if len(meshes_to_process) == 1:
                    self._status_label.text = f"Success: Created {created_paths[0]}"
                else:
                    self._status_label.text = f"Success: Created {success_count} meshes"
                    if failed_count > 0:
                        self._status_label.text += f", {failed_count} failed"
            else:
                self._status_label.text = "Error: Failed to create expanded objects"
                print(f"[normal_expansion.python_ui_extension] Failed to create expanded meshes")

        except Exception as e:
            error_msg = f"Error: {str(e)}"
            self._status_label.text = error_msg
            print(f"[normal_expansion.python_ui_extension] Exception: {e}")
            import traceback
            traceback.print_exc()

    def _expand_points_along_normals(self, points, normals, expansion_amount, normals_interpolation=None, mesh=None):
        """Expand points along their normals by the specified amount (preserves shape)."""
        expanded_points = []

        # Handle different normal interpolation types
        if normals and normals_interpolation:
            if normals_interpolation == UsdGeom.Tokens.faceVarying:
                # Face-varying: one normal per face-vertex
                # Need to map to vertex normals
                if mesh:
                    face_vertex_indices = mesh.GetFaceVertexIndicesAttr().Get()
                    face_vertex_counts = mesh.GetFaceVertexCountsAttr().Get()

                    # Compute vertex normals from face-varying normals
                    vertex_normals = {}
                    vertex_counts = {}

                    idx = 0
                    for face_idx, vertex_count in enumerate(face_vertex_counts):
                        for v in range(vertex_count):
                            if idx < len(normals):
                                vertex_idx = face_vertex_indices[idx]
                                if vertex_idx not in vertex_normals:
                                    vertex_normals[vertex_idx] = Gf.Vec3f(0, 0, 0)
                                    vertex_counts[vertex_idx] = 0
                                vertex_normals[vertex_idx] += normals[idx]
                                vertex_counts[vertex_idx] += 1
                            idx += 1

                    # Average the normals
                    for vertex_idx in vertex_normals:
                        if vertex_counts[vertex_idx] > 0:
                            vertex_normals[vertex_idx] /= vertex_counts[vertex_idx]

                    # Use computed vertex normals
                    for i, point in enumerate(points):
                        if i in vertex_normals:
                            normal = vertex_normals[i]
                            normal_length = (normal[0]**2 + normal[1]**2 + normal[2]**2)**0.5
                            if normal_length > 0.0001:
                                normal = Gf.Vec3f(
                                    normal[0] / normal_length,
                                    normal[1] / normal_length,
                                    normal[2] / normal_length
                                )
                                expanded_point = Gf.Vec3f(
                                    point[0] + normal[0] * expansion_amount,
                                    point[1] + normal[1] * expansion_amount,
                                    point[2] + normal[2] * expansion_amount
                                )
                                expanded_points.append(expanded_point)
                            else:
                                expanded_points.append(point)
                        else:
                            expanded_points.append(point)
                    return expanded_points

        # Default: vertex or uniform normals
        for i, point in enumerate(points):
            # Get normal for this point
            if normals and i < len(normals):
                normal = normals[i]
                # Normalize normal if needed
                normal_length = (normal[0]**2 + normal[1]**2 + normal[2]**2)**0.5
                if normal_length > 0.0001:
                    normal = Gf.Vec3f(
                        normal[0] / normal_length,
                        normal[1] / normal_length,
                        normal[2] / normal_length
                    )
                else:
                    # If normal is invalid, don't expand (keep original point)
                    expanded_points.append(point)
                    continue
            else:
                # If no normals, don't expand (keep original point)
                expanded_points.append(point)
                continue

            # Expand point along normal only (this preserves the shape)
            expanded_point = Gf.Vec3f(
                point[0] + normal[0] * expansion_amount,
                point[1] + normal[1] * expansion_amount,
                point[2] + normal[2] * expansion_amount
            )
            expanded_points.append(expanded_point)

        return expanded_points

    def _create_expanded_mesh(self, stage, source_prim, expanded_points, source_mesh, container_xform_path):
        """Create a new mesh with expanded points."""
        try:
            # Use container Xform as parent for new mesh
            base_name = source_prim.GetName()
            new_name = f"{base_name}_Expanded"
            new_prim_path = container_xform_path.AppendChild(new_name)

            # Ensure path is unique
            counter = 1
            while stage.GetPrimAtPath(new_prim_path).IsValid():
                new_name = f"{base_name}_Expanded_{counter:02d}"
                new_prim_path = container_xform_path.AppendChild(new_name)
                counter += 1

            # Create new mesh prim
            new_mesh = UsdGeom.Mesh.Define(stage, new_prim_path)

            # Copy transform from source prim to new mesh
            source_xformable = UsdGeom.Xformable(source_prim)
            new_xformable = UsdGeom.Xformable(new_mesh)
            if source_xformable and new_xformable:
                # Get the local transform matrix from source
                time = Usd.TimeCode.Default()
                source_local_xform = source_xformable.GetLocalTransformation(time)

                # Get all ordered xform ops from source
                source_ops = source_xformable.GetOrderedXformOps()
                if source_ops:
                    # Create corresponding xform ops in new mesh
                    new_ops = []
                    for source_op in source_ops:
                        op_type = source_op.GetOpType()
                        # Extract suffix from attribute name (e.g., "xformOp:translate:foo" -> "foo")
                        op_attr = source_op.GetAttr()
                        op_suffix = ""
                        if op_attr:
                            attr_name = op_attr.GetName()
                            # Parse suffix from attribute name (format: "xformOp:type:suffix" or "xformOp:type")
                            parts = attr_name.split(":")
                            if len(parts) >= 3:
                                op_suffix = parts[2]  # Get suffix after "xformOp:type:"
                        precision = source_op.GetPrecision()
                        is_inverse = source_op.IsInverseOp()
                        new_op = None

                        if op_type == UsdGeom.XformOp.TypeTransform:
                            new_op = new_xformable.AddTransformOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeTranslate:
                            new_op = new_xformable.AddTranslateOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateXYZ:
                            new_op = new_xformable.AddRotateXYZOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateXZY:
                            new_op = new_xformable.AddRotateXZYOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateYXZ:
                            new_op = new_xformable.AddRotateYXZOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateYZX:
                            new_op = new_xformable.AddRotateYZXOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateZXY:
                            new_op = new_xformable.AddRotateZXYOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateZYX:
                            new_op = new_xformable.AddRotateZYXOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateX:
                            new_op = new_xformable.AddRotateXOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateY:
                            new_op = new_xformable.AddRotateYOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeRotateZ:
                            new_op = new_xformable.AddRotateZOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))
                        elif op_type == UsdGeom.XformOp.TypeScale:
                            new_op = new_xformable.AddScaleOp(precision, op_suffix, is_inverse)
                            new_op.Set(source_op.Get(time))

                        if new_op:
                            new_ops.append(new_op)

                    # Set the xform op order using the XformOp objects
                    if new_ops:
                        new_xformable.SetXformOpOrder(new_ops)
                else:
                    # If no explicit xform ops, use the computed local transform
                    # Add a single transform op with the local matrix
                    transform_op = new_xformable.AddTransformOp()
                    transform_op.Set(source_local_xform)

            # Copy face data from source mesh
            face_vertex_indices_attr = source_mesh.GetFaceVertexIndicesAttr()
            face_vertex_counts_attr = source_mesh.GetFaceVertexCountsAttr()

            if face_vertex_indices_attr and face_vertex_counts_attr:
                face_vertex_indices = list(face_vertex_indices_attr.Get())
                face_vertex_counts = list(face_vertex_counts_attr.Get())

                # If direction is inward, flip face normals by reversing vertex order
                if not self._expand_outward:
                    idx = 0
                    for vertex_count in face_vertex_counts:
                        # Reverse the vertex order for this face
                        face_start = idx
                        face_end = idx + vertex_count
                        face_vertex_indices[face_start:face_end] = reversed(face_vertex_indices[face_start:face_end])
                        idx += vertex_count

                new_mesh.CreateFaceVertexIndicesAttr(face_vertex_indices)
                new_mesh.CreateFaceVertexCountsAttr(face_vertex_counts)
            elif face_vertex_indices_attr:
                new_mesh.CreateFaceVertexIndicesAttr(face_vertex_indices_attr.Get())
            elif face_vertex_counts_attr:
                new_mesh.CreateFaceVertexCountsAttr(face_vertex_counts_attr.Get())

            # Set expanded points
            new_mesh.CreatePointsAttr(expanded_points)

            # Don't copy normals - let the system recompute them based on the new geometry
            # This prevents distortion issues
            # The normals will be automatically computed from the face geometry

            # Copy other attributes if needed
            # UVs, colors, etc.
            primvar_api = UsdGeom.PrimvarsAPI(source_mesh)
            new_primvar_api = UsdGeom.PrimvarsAPI(new_mesh)

            # Copy display color if exists
            display_color_attr = source_mesh.GetDisplayColorAttr()
            if display_color_attr:
                new_mesh.CreateDisplayColorAttr(display_color_attr.Get())

            # Copy material binding if exists
            try:
                from pxr import UsdShade
                binding_api = UsdShade.MaterialBindingAPI(source_prim)
                material = binding_api.GetDirectBinding().GetMaterial()
                if material:
                    new_binding_api = UsdShade.MaterialBindingAPI(new_mesh)
                    new_binding_api.Bind(material)
            except Exception:
                pass  # Material binding is optional

            return str(new_prim_path)

        except Exception as e:
            print(f"[normal_expansion.python_ui_extension] Error creating expanded mesh: {e}")
            import traceback
            traceback.print_exc()
            return None
